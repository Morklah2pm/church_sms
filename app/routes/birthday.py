from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_required, current_user
from app import db
from app.models import Member, BirthdayMessage, MessageLog
from app.tasks import send_manual_birthday_messages
from app.sms_utils import send_birthday_messages
from datetime import datetime, date, time
from sqlalchemy import extract
from app.routes.VelstackServiceProvider import VelstackSMS
birthday_bp = Blueprint('birthday', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


@birthday_bp.route('/')
@login_required
def birthday_dashboard():
    """Birthday management dashboard"""
    church_id = get_current_church_id()
    today = date.today()
    
    # Today's birthdays
    todays_birthdays = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        extract('month', Member.date_of_birth) == today.month,
        extract('day', Member.date_of_birth) == today.day
    ).all()
    
    # This week's birthdays
    from datetime import timedelta
    week_end = today + timedelta(days=7)
    
    this_week = []
    for i in range(7):
        check_date = today + timedelta(days=i)
        members = Member.query.filter(
            Member.church_id == church_id,
            Member.is_active == True,
            extract('month', Member.date_of_birth) == check_date.month,
            extract('day', Member.date_of_birth) == check_date.day
        ).all()
        if members:
            this_week.extend([(m, check_date) for m in members])
    
    # This month's birthdays
    this_month = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        extract('month', Member.date_of_birth) == today.month
    ).order_by(extract('day', Member.date_of_birth)).all()
    
    # Get birthday message configuration
    birthday_config = BirthdayMessage.query.filter(
        (BirthdayMessage.church_id == church_id) | (BirthdayMessage.church_id.is_(None)),
        BirthdayMessage.is_active == True
    ).first()
    
    # Recent birthday messages sent
    recent_messages = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        MessageLog.message_type.in_(['birthday_celebrant', 'birthday_notification'])
    ).order_by(MessageLog.sent_at.desc()).limit(10).all()
    
    return render_template('birthday/dashboard.html',
        todays_birthdays=todays_birthdays,
        this_week=this_week,
        this_month=this_month,
        birthday_config=birthday_config,
        recent_messages=recent_messages
    )


@birthday_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def birthday_settings():
    """Configure birthday message settings"""
    church_id = get_current_church_id()
    
    # Get or create settings
    config = BirthdayMessage.query.filter(
        (BirthdayMessage.church_id == church_id) | (BirthdayMessage.church_id.is_(None))
    ).first()
    
    if request.method == 'POST':
        if not config:
            config = BirthdayMessage(church_id=church_id)
            db.session.add(config)
        
        config.celebrant_message = request.form.get('celebrant_message')
        config.others_message = request.form.get('others_message')
        config.send_to_others = request.form.get('send_to_others') == 'on'
        
        send_time_str = request.form.get('send_time', '08:00')
        config.send_time = datetime.strptime(send_time_str, '%H:%M').time()
        
        config.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        
        flash('Birthday message settings updated!', 'success')
        return redirect(url_for('birthday.birthday_dashboard'))
    
    # Default messages if no config
    default_celebrant = (
        "Happy Birthday {name}! 🎂🎉\n\n"
        "May the Lord bless you abundantly on this special day. "
        "May His grace and favor follow you all the days of your life. "
        "Wishing you joy, peace, and prosperity!\n\n"
        "With love from your Church Family ❤️"
    )
    
    default_others = (
        "Dear {name},\n\n"
        "Today is {celebrant_name}'s birthday! 🎂\n\n"
        "Please join us in celebrating and wishing them a blessed birthday. "
        "Send them your warm wishes and prayers!\n\n"
        "- Your Church Family"
    )
    
    return render_template('birthday/settings.html',
        config=config,
        default_celebrant=default_celebrant,
        default_others=default_others
    )


@birthday_bp.route('/send/<int:member_id>', methods=['POST'])
@login_required
def send_birthday_message(member_id):
    """Manually send birthday message to a specific member"""
    church_id = get_current_church_id()
    member = Member.query.get_or_404(member_id)
    
    # Get birthday configuration
    config = BirthdayMessage.query.filter(
        (BirthdayMessage.church_id == church_id) | (BirthdayMessage.church_id.is_(None)),
        BirthdayMessage.is_active == True
    ).first()
    
    if not config:
        flash('Please configure birthday messages first.', 'warning')
        return redirect(url_for('birthday.birthday_settings'))
    
    # Get other members if sending to others
    other_members = []
    if config.send_to_others:
        other_members = Member.query.filter(
            Member.church_id == church_id,
            Member.is_active == True,
            Member.receive_sms == True,
            Member.id != member_id
        ).all()
    
    # Send messages
    results = send_birthday_messages(
        celebrant=member,
        celebrant_message=config.celebrant_message,
        others_message=config.others_message,
        other_members=other_members,
        user_id=current_user.id
    )
    
    # Update church_id in logs
    for log in MessageLog.query.filter(
        MessageLog.sent_by == current_user.id,
        MessageLog.message_type.in_(['birthday_celebrant', 'birthday_notification'])
    ).order_by(MessageLog.id.desc()).limit(len(other_members) + 1):
        log.church_id = church_id
    db.session.commit()
    
    if results['celebrant_sent']:
        flash(f'Birthday message sent to {member.full_name}!', 'success')
    else:
        flash(f'Failed to send message to {member.full_name}.', 'danger')
    
    if config.send_to_others:
        flash(f'Notification sent to {results["others_sent"]} members.', 'info')
    
    return redirect(url_for('birthday.birthday_dashboard'))


@birthday_bp.route('/send-all-today', methods=['POST'])
@login_required
def send_all_today():
    """Send birthday messages to all celebrants today"""
    church_id = get_current_church_id()
    today = date.today()
    
    # Get today's birthdays
    celebrants = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        Member.receive_sms == True,
        extract('month', Member.date_of_birth) == today.month,
        extract('day', Member.date_of_birth) == today.day
    ).all()
    
    if not celebrants:
        flash('No birthdays today!', 'info')
        return redirect(url_for('birthday.birthday_dashboard'))
    
    # Get birthday configuration
    config = BirthdayMessage.query.filter(
        (BirthdayMessage.church_id == church_id) | (BirthdayMessage.church_id.is_(None)),
        BirthdayMessage.is_active == True
    ).first()
    
    if not config:
        flash('Please configure birthday messages first.', 'warning')
        return redirect(url_for('birthday.birthday_settings'))
    
    # Get all members for notification
    all_members = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        Member.receive_sms == True
    ).all() if config.send_to_others else []
    
    total_celebrants_sent = 0
    total_others_sent = 0
    
    for celebrant in celebrants:
        results = send_birthday_messages(
            celebrant=celebrant,
            celebrant_message=config.celebrant_message,
            others_message=config.others_message,
            other_members=all_members if config.send_to_others else [],
            user_id=current_user.id
        )
        
        if results['celebrant_sent']:
            total_celebrants_sent += 1
        total_others_sent += results['others_sent']
    
    # Update church_id in logs
    for log in MessageLog.query.filter(
        MessageLog.sent_by == current_user.id,
        MessageLog.message_type.in_(['birthday_celebrant', 'birthday_notification'])
    ).filter(MessageLog.church_id.is_(None)):
        log.church_id = church_id
    db.session.commit()
    
    flash(f'Birthday messages sent to {total_celebrants_sent} celebrants. '
          f'{total_others_sent} notifications sent to other members.', 'success')
    
    return redirect(url_for('birthday.birthday_dashboard'))


@birthday_bp.route('/calendar/<int:year>')
@birthday_bp.route('/calendar')
@login_required
def birthday_calendar(year=None):
    """View birthday calendar"""
    church_id = get_current_church_id()
    
    # Get year from param or default to current year
    if year is None:
        year = date.today().year
    
    # Get all members with birthdays for the year
    members = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        Member.date_of_birth.isnot(None)
    ).all()
    
    # Group by month and day
    birthdays_by_day = {}
    for member in members:
        if member.date_of_birth:
            month = member.date_of_birth.month
            day = member.date_of_birth.day
            key = (month, day)
            if key not in birthdays_by_day:
                birthdays_by_day[key] = []
            birthdays_by_day[key].append(member)
    
    return render_template('birthday/calendar.html',
        year=year,
        birthdays_by_day=birthdays_by_day
    )


@birthday_bp.route('/upcoming')
@login_required
def upcoming_birthdays():
    """View upcoming birthdays for the next 30 days"""
    church_id = get_current_church_id()
    today = date.today()
    
    from datetime import timedelta
    
    upcoming = []
    for i in range(30):
        check_date = today + timedelta(days=i)
        members = Member.query.filter(
            Member.church_id == church_id,
            Member.is_active == True,
            extract('month', Member.date_of_birth) == check_date.month,
            extract('day', Member.date_of_birth) == check_date.day
        ).all()
        
        for member in members:
            upcoming.append({
                'member': member,
                'date': check_date,
                'days_until': i,
                'age': member.age + 1 if member.age else None  # Age they'll turn
            })
    
    return render_template('birthday/upcoming.html', upcoming=upcoming)


@birthday_bp.route('/history')
@login_required
def birthday_history():
    """View birthday message history"""
    church_id = get_current_church_id()
    
    messages = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        MessageLog.message_type.in_(['birthday_celebrant', 'birthday_notification'])
    ).order_by(MessageLog.sent_at.desc()).limit(100).all()
    
    return render_template('birthday/history.html', messages=messages)
