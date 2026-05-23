import logging
from datetime import datetime
from flask import Blueprint, render_template, request, flash, redirect, url_for, current_app
from flask_login import login_required, current_user
from app import db
from app.models import Member, SMSLog, MessageTemplate
from app.sms_utils import VelstackProvider, format_phone

sms_bp = Blueprint('sms', __name__)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Recipient helpers
# ---------------------------------------------------------------------------

def _get_phones(recipient_type: str) -> list[str]:
    """Resolve form inputs to a list of raw phone strings."""
    if recipient_type == 'all':
        members = Member.query.filter(Member.phone.isnot(None), Member.phone != '').all()
        return [m.phone for m in members]

    if recipient_type == 'group':
        query = Member.query.filter(Member.phone.isnot(None), Member.phone != '')
        if category := request.form.get('category'):
            query = query.filter_by(category=category)
        if gender := request.form.get('gender'):
            query = query.filter_by(gender=gender)
        return [m.phone for m in query.all()]

    # individual
    phone = request.form.get('phone', '').strip()
    return [phone] if phone else []


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@sms_bp.route('/sms')
@login_required
def sms_dashboard():
    templates = MessageTemplate.query.order_by(MessageTemplate.name).all()
    return render_template('sms/send.html', templates=templates)


@sms_bp.route('/sms/send', methods=['POST'])
@login_required
def send_sms():
    message = request.form.get('message', '').strip()

    # Use template content if a template was selected and message is empty
    if not message and (tid := request.form.get('template_id')):
        template = MessageTemplate.query.get(tid)
        if template:
            message = template.content

    if not message:
        flash('Message cannot be empty.', 'danger')
        return redirect(url_for('sms.sms_dashboard'))

    phones = _get_phones(request.form.get('recipient_type', 'individual'))
    if not phones:
        flash('No valid recipients found.', 'warning')
        return redirect(url_for('sms.sms_dashboard'))

    provider = VelstackProvider()
    sent = failed = 0

    for raw_phone in phones:
        phone = format_phone(raw_phone)
        result = provider.send(phone, message)
        success = result['status'] == 'sent'

        db.session.add(SMSLog(
            sender_id=current_user.id,
            church_id=getattr(current_user, 'church_id', None),
            recipient=phone,
            message=message,
            status='sent' if success else 'failed',
            api_response=str(result.get('message_id') or result.get('error', '')),
            timestamp=datetime.utcnow(),
        ))

        if success:
            sent += 1
        else:
            failed += 1
            logger.warning("SMS failed to %s: %s", phone, result.get('error'))

    db.session.commit()

    flash(
        f'Campaign complete: {sent} sent, {failed} failed.',
        'success' if failed == 0 else 'warning',
    )
    return redirect(url_for('sms.sms_history'))


@sms_bp.route('/sms/history')
@login_required
def sms_history():
    page = request.args.get('page', 1, type=int)
    logs = SMSLog.query.order_by(SMSLog.timestamp.desc()).paginate(page=page, per_page=20)
    return render_template('sms/history.html', logs=logs)


@sms_bp.route('/sms/templates', methods=['GET', 'POST'])
@login_required
def templates():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        content = request.form.get('content', '').strip()
        if name and content:
            db.session.add(MessageTemplate(name=name, content=content, created_by=current_user.id))
            db.session.commit()
            flash('Template created.', 'success')
            return redirect(url_for('sms.templates'))

    return render_template(
        'sms/templates.html',
        templates=MessageTemplate.query.order_by(MessageTemplate.name).all(),
    )


@sms_bp.route('/sms/templates/delete/<int:template_id>', methods=['POST'])
@login_required
def delete_template(template_id):
    db.session.delete(MessageTemplate.query.get_or_404(template_id))
    db.session.commit()
    flash('Template deleted.', 'info')
    return redirect(url_for('sms.templates'))