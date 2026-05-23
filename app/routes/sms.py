from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models import (
    Member, MessageTemplate, MessageLog, SMSSettings, 
    BirthdayMessage, Church
)
from app.sms_utils import (
    send_single_sms, send_bulk_sms_to_members, 
    get_sms_provider, format_phone_number, MockSMSProvider
)
from datetime import datetime, date
from sqlalchemy import extract
from app.routes.VelstackServiceProvider import VelstackSMS

sms_bp = Blueprint('sms', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id

@sms_bp.route('/')
@login_required
def sms_dashboard():
    """SMS Dashboard"""
    church_id = get_current_church_id()
    
    # Get statistics
    today = date.today()
    
    messages_today = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        db.func.date(MessageLog.sent_at) == today
    ).count()
    
    messages_this_month = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        db.extract('month', MessageLog.sent_at) == today.month,
        db.extract('year', MessageLog.sent_at) == today.year
    ).count()
    
    # Get SMS balance
    provider = get_sms_provider()
    balance_info = provider.get_balance()
    
    # Recent messages
    recent_messages = MessageLog.query.filter_by(
        church_id=church_id
    ).order_by(MessageLog.sent_at.desc()).limit(10).all()
    
    return render_template('sms/dashboard.html',
        messages_today=messages_today,
        messages_this_month=messages_this_month,
        balance_info=balance_info,
        recent_messages=recent_messages
    )


@sms_bp.route('/send', methods=['GET', 'POST'])
@login_required
def send_sms():
    """Send SMS to selected members"""
    church_id = get_current_church_id()


    if request.method == 'POST':
        message = request.form.get('message')
        recipient_type = request.form.get('recipient_type')  # all, selected, group
        
        if not message:
            flash('Please enter a message.', 'danger')
            return redirect(url_for('sms.send_sms'))
        
        # Get recipients based on type
        if recipient_type == 'all':
            members = Member.query.filter_by(
                church_id=church_id, 
                is_active=True, 
                receive_sms=True
            ).all()
        elif recipient_type == 'selected':
            member_ids = request.form.getlist('member_ids')
            members = Member.query.filter(
                Member.id.in_(member_ids),
                Member.is_active == True,
                Member.receive_sms == True
            ).all()
        elif recipient_type == 'group':
            group = request.form.get('group')  # gender, category, department
            group_value = request.form.get('group_value')
            
            query = Member.query.filter_by(
                church_id=church_id,
                is_active=True,
                receive_sms=True
            )
            
            if group == 'gender':
                query = query.filter_by(gender=group_value)
            elif group == 'category':
                query = query.filter_by(category=group_value)
            elif group == 'department':
                query = query.filter_by(department=group_value)
            
            members = query.all()
        else:
            members = []
        
        if not members:
            flash('No recipients selected.', 'warning')
            return redirect(url_for('sms.send_sms'))
        
        # Send messages using VelstackSMS
        api_key = current_app.config.get('VELSTACK_API_KEY')
        sender_id = current_app.config.get('VELSTACK_SENDER_ID', 'Velstack')
        
        # Format phone numbers (local format without +233)
        recipients = []
        for member in members:
            if member.phone_number:
                phone = member.phone_number.lstrip('+')
                if phone.startswith('233'):
                    phone = phone[3:]  # Remove country code, keep local number
                recipients.append(phone)
        
        if not recipients:
            flash('No valid phone numbers found.', 'warning')
            return redirect(url_for('sms.send_sms'))
        
        # Send bulk SMS
        sms = VelstackSMS()
        print(f"[VelstackSMS] Config: api_key={current_app.config.get('VELSTACK_API_KEY')}")

        response = sms.send(recipients=recipients, message=message)
        
        # Log the full response
        print(f"[VelstackSMS] Response: {response}")
        print(f"[VelstackSMS] Success: {response.success}")
        print(f"[VelstackSMS] Message: {response.message}")
        print(f"[VelstackSMS] Message ID: {response.message_id}")
        print(f"[VelstackSMS] Raw: {response.raw}")
        
        # Log messages
        sent_count = 0
        failed_count = 0
        for phone in recipients:
            log = MessageLog(
                phone_number=f"+233{phone}",
                message_content=message,
                message_type='bulk',
                status='sent' if response.success else 'failed',
                sent_by=current_user.id,
                church_id=church_id
            )
            if response.success:
                log.sent_at = datetime.utcnow()
                log.api_response = str(response.raw)
                sent_count += 1
            else:
                log.api_response = f"Error: {response.message} | Raw: {response.raw}"
                failed_count += 1
            db.session.add(log)
        
        db.session.commit()
        
        flash(f'Messages sent: {sent_count} successful, {failed_count} failed.', 
              'success' if sent_count > 0 else 'danger')
        
        return redirect(url_for('sms.sms_dashboard'))
    
    # Get members for selection
    members = Member.query.filter_by(
        church_id=church_id,
        is_active=True,
        receive_sms=True
    ).order_by(Member.first_name).all()
    
    # Get departments for grouping
    departments = db.session.query(Member.department).filter(
        Member.church_id == church_id,
        Member.department.isnot(None)
    ).distinct().all()
    
    # Get templates
    templates = MessageTemplate.query.filter(
        (MessageTemplate.church_id == church_id) | (MessageTemplate.church_id.is_(None)),
        MessageTemplate.is_active == True
    ).all()
    
    return render_template('sms/send.html',
        members=members,
        departments=[d[0] for d in departments if d[0]],
        templates=templates
    )


@sms_bp.route('/send-single', methods=['GET', 'POST'])
@sms_bp.route('/send-single/<int:member_id>', methods=['GET', 'POST'])
@login_required
def send_single(member_id=None):
    """Send SMS to a single number or member"""
    church_id = get_current_church_id()
    
    # Get selected member if member_id is provided
    selected_member = None
    if member_id:
        selected_member = Member.query.filter_by(id=member_id, church_id=church_id).first()
    
    if request.method == 'POST':
        phone_number = request.form.get('phone')
        message = request.form.get('message')
        
        if not phone_number or not message:
            flash('Please enter phone number and message.', 'danger')
            return redirect(url_for('sms.send_single'))
        
        # Format phone number (local format without +233)
        phone = phone_number.lstrip('+')
        if phone.startswith('233'):
            phone = phone[3:]  # Remove country code, keep local number
        
        # Send message using VelstackSMS (use send with array)
        sms = VelstackSMS()
        response = sms.send(recipients=[phone], message=message)
        
        # Log the full response
        print(f"[VelstackSMS] Response: {response}")
        print(f"[VelstackSMS] Success: {response.success}")
        print(f"[VelstackSMS] Message: {response.message}")
        print(f"[VelstackSMS] Message ID: {response.message_id}")
        print(f"[VelstackSMS] Raw: {response.raw}")
        
        # Log message
        log = MessageLog(
            phone_number=f"+233{phone}",
            message_content=message,
            message_type='single',
            status='sent' if response.success else 'failed',
            sent_by=current_user.id,
            church_id=church_id
        )
        if response.success:
            log.sent_at = datetime.utcnow()
            log.api_response = str(response.raw)
        else:
            log.api_response = f"Error: {response.message} | Raw: {response.raw}"
        db.session.add(log)
        db.session.commit()
        
        if response.success:
            flash('Message sent successfully!', 'success')
        else:
            flash(f'Failed to send message: {response.message}', 'danger')
        
        return redirect(url_for('sms.sms_dashboard'))
    
    # Get all members for the dropdown (only for GET request or when not pre-selected)
    members = Member.query.filter_by(church_id=church_id, is_active=True).order_by(Member.first_name).all()
    
    return render_template('sms/send_single.html', members=members, selected_member=selected_member)


@sms_bp.route('/history')
@login_required
def message_history():
    """View message history"""
    church_id = get_current_church_id()
    
    # Get filter parameters
    message_type = request.args.get('type')
    status = request.args.get('status')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    
    query = MessageLog.query.filter_by(church_id=church_id)
    
    if message_type:
        query = query.filter_by(message_type=message_type)
    if status:
        query = query.filter_by(status=status)
    if date_from:
        query = query.filter(MessageLog.sent_at >= datetime.strptime(date_from, '%Y-%m-%d'))
    if date_to:
        query = query.filter(MessageLog.sent_at <= datetime.strptime(date_to, '%Y-%m-%d'))
    
    messages = query.order_by(MessageLog.sent_at.desc()).limit(100).all()
    
    return render_template('sms/history.html', messages=messages)


@sms_bp.route('/history/export')
@login_required
def export_history():
    """Export message history as CSV"""
    import csv
    from flask import make_response
    
    church_id = get_current_church_id()
    
    # Get all messages
    messages = MessageLog.query.filter_by(
        church_id=church_id
    ).order_by(MessageLog.sent_at.desc()).all()
    
    # Create CSV response
    today = date.today()
    response = make_response()
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=sms_history_{today}.csv'
    
    writer = csv.writer(response)
    writer.writerow(['Date', 'Time', 'Recipient', 'Phone', 'Message', 'Type', 'Status', 'Error'])
    
    for m in messages:
        writer.writerow([
            m.sent_at.strftime('%Y-%m-%d') if m.sent_at else '',
            m.sent_at.strftime('%H:%M') if m.sent_at else '',
            m.recipient_name or '',
            m.phone_number or '',
            m.message or '',
            m.message_type or '',
            m.status or '',
            m.error_message or ''
        ])
    
    return response


@sms_bp.route('/templates')
@login_required
def list_templates():
    """List message templates"""
    church_id = get_current_church_id()
    
    templates = MessageTemplate.query.filter(
        (MessageTemplate.church_id == church_id) | (MessageTemplate.church_id.is_(None))
    ).all()
    
    return render_template('sms/templates.html', templates=templates)


@sms_bp.route('/templates/add', methods=['GET', 'POST'])
@login_required
def add_template():
    """Add message template"""
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        template = MessageTemplate(
            church_id=church_id,
            name=request.form.get('name'),
            template_type=request.form.get('template_type'),
            content=request.form.get('content'),
            variables=request.form.get('variables'),
            created_by=current_user.id
        )
        
        db.session.add(template)
        db.session.commit()
        
        flash('Template created successfully!', 'success')
        return redirect(url_for('sms.list_templates'))
    
    return render_template('sms/add_template.html')


@sms_bp.route('/templates/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_template(id):
    """Edit message template"""
    template = MessageTemplate.query.get_or_404(id)
    
    if request.method == 'POST':
        template.name = request.form.get('name')
        template.template_type = request.form.get('template_type')
        template.content = request.form.get('content')
        template.variables = request.form.get('variables')
        template.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        
        flash('Template updated successfully!', 'success')
        return redirect(url_for('sms.list_templates'))
    
    return render_template('sms/edit_template.html', template=template)


@sms_bp.route('/templates/delete/<int:id>')
@login_required
def delete_template(id):
    """Delete message template"""
    template = MessageTemplate.query.get_or_404(id)
    db.session.delete(template)
    db.session.commit()
    
    flash('Template deleted.', 'success')
    return redirect(url_for('sms.list_templates'))


@sms_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def sms_settings():
    """SMS API settings"""
    church_id = get_current_church_id()
    
    # Get or create settings
    settings = SMSSettings.query.filter(
        (SMSSettings.church_id == church_id) | (SMSSettings.church_id.is_(None))
    ).first()
    
    # Calculate SMS usage
    today = date.today()
    messages_this_month = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        extract('month', MessageLog.sent_at) == today.month,
        extract('year', MessageLog.sent_at) == today.year,
        MessageLog.status == 'sent'
    ).count()
    
    # Get balance from provider
    provider = get_sms_provider()
    balance_info = provider.get_balance()
    
    # Parse balance
    sms_remaining = 0
    if balance_info.get('status') == 'success':
        balance_str = balance_info.get('balance', '0')
        # Handle different formats: "$100.00", "GHS 50.00", "50"
        balance_str = balance_str.replace('$', '').replace('GHS ', '').replace('GHS', '').strip()
        try:
            sms_remaining = float(balance_str)
        except:
            sms_remaining = 0
    
    # If mock provider, show message
    if isinstance(provider, MockSMSProvider):
        sms_remaining = 0  # Mock doesn't have real balance
    
    # Default monthly limit (can be configured)
    sms_limit = 1000  # Default limit
    
    # Convert to dict for template
    settings_dict = {}
    if settings:
        settings_dict = {
            'provider': settings.provider or 'africastalking',
            'api_key': settings.api_key or '',
            'api_secret': settings.api_secret or '',
            'sender_id': settings.sender_id or 'CHURCH',
            'username': settings.username or '',
            'api_url': settings.api_url or '',
            'is_active': settings.is_active
        }
    else:
        settings_dict = {
            'provider': 'africastalking',
            'api_key': '',
            'api_secret': '',
            'sender_id': 'CHURCH',
            'username': '',
            'api_url': '',
            'is_active': True
        }
    
    if request.method == 'POST':
        if not settings:
            settings = SMSSettings(church_id=church_id)
            db.session.add(settings)
        
        settings.provider = request.form.get('provider')
        settings.api_key = request.form.get('api_key')
        settings.api_secret = request.form.get('api_secret')
        settings.sender_id = request.form.get('sender_id')
        settings.username = request.form.get('username')
        settings.api_url = request.form.get('api_url')
        settings.is_active = request.form.get('enable_sms') == 'on'
        
        db.session.commit()
        
        flash('SMS settings updated successfully!', 'success')
        return redirect(url_for('sms.sms_settings'))
    
    return render_template('sms/settings.html', 
        settings=settings_dict,
        sms_used=messages_this_month,
        sms_limit=sms_limit,
        sms_remaining=sms_remaining,
        is_mock=isinstance(provider, MockSMSProvider)
    )


@sms_bp.route('/check-balance')
@login_required
def check_balance():
    """Check SMS balance"""
    provider = get_sms_provider()
    balance_info = provider.get_balance()
    
    # Update settings with balance
    settings = SMSSettings.query.filter_by(is_active=True).first()
    if settings and balance_info.get('status') == 'success':
        settings.balance = float(balance_info.get('balance', '0').replace('GHS ', '').replace('$', ''))
        settings.last_balance_check = datetime.utcnow()
        db.session.commit()
    
    return jsonify(balance_info)


@sms_bp.route('/api/preview', methods=['POST'])
@login_required
def preview_message():
    """Preview personalized message"""
    message = request.json.get('message', '')
    
    # Sample personalization
    preview = message.replace('{name}', 'John')
    preview = preview.replace('{full_name}', 'John Doe')
    preview = preview.replace('{celebrant_name}', 'Jane Smith')
    preview = preview.replace('{event_title}', 'Sunday Service')
    preview = preview.replace('{event_date}', 'March 1, 2026')
    preview = preview.replace('{event_time}', '9:00 AM')
    preview = preview.replace('{location}', 'Main Auditorium')
    preview = preview.replace('{days_until}', '3')
    
    return jsonify({
        'preview': preview,
        'character_count': len(preview),
        'sms_count': (len(preview) // 160) + 1
    })
