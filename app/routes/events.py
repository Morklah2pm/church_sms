from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_required, current_user
from app import db
from app.models import Event, EventNotification, Member
from app.tasks import send_manual_event_notification
from datetime import datetime, date, timedelta

events_bp = Blueprint('events', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


@events_bp.route('/')
@login_required
def list_events():
    church_id = get_current_church_id()
    
    # Get filter parameters
    status = request.args.get('status', 'upcoming')
    event_type = request.args.get('type')
    
    query = Event.query.filter_by(church_id=church_id)
    
    if status:
        query = query.filter_by(status=status)
    if event_type:
        query = query.filter_by(event_type=event_type)
    
    events = query.order_by(Event.event_date).all()
    
    return render_template('events/list.html', events=events, current_status=status)


@events_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add_event():
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        # Parse dates
        event_date_str = request.form.get('event_date')
        event_time_str = request.form.get('event_time', '00:00')
        event_datetime = datetime.strptime(f'{event_date_str} {event_time_str}', '%Y-%m-%d %H:%M')
        
        end_date = None
        if request.form.get('end_date'):
            end_time_str = request.form.get('end_time', '23:59')
            end_date = datetime.strptime(f'{request.form.get("end_date")} {end_time_str}', '%Y-%m-%d %H:%M')
        
        event = Event(
            church_id=church_id,
            title=request.form.get('title'),
            description=request.form.get('description'),
            event_date=event_datetime,
            end_date=end_date,
            location=request.form.get('location'),
            event_type=request.form.get('event_type'),
            is_recurring=request.form.get('is_recurring') == 'on',
            recurrence_pattern=request.form.get('recurrence_pattern'),
            send_reminder=request.form.get('send_reminder') == 'on',
            reminder_days_before=int(request.form.get('reminder_days_before', 1)),
            countdown_enabled=request.form.get('countdown_enabled') == 'on',
            countdown_intervals=request.form.get('countdown_intervals'),
            notify_on_start=request.form.get('notify_on_start') == 'on',
            custom_message=request.form.get('custom_message'),
            target_attendance=int(request.form.get('target_attendance')) if request.form.get('target_attendance') else None,
            created_by=current_user.id
        )
        
        db.session.add(event)
        db.session.commit()
        
        flash(f'Event "{event.title}" created successfully!', 'success')
        return redirect(url_for('events.list_events'))
    
    return render_template('events/add.html')


@events_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_event(id):
    event = Event.query.get_or_404(id)
    
    if request.method == 'POST':
        # Parse dates
        event_date_str = request.form.get('event_date')
        event_time_str = request.form.get('event_time', '00:00')
        event.event_date = datetime.strptime(f'{event_date_str} {event_time_str}', '%Y-%m-%d %H:%M')
        
        if request.form.get('end_date'):
            end_time_str = request.form.get('end_time', '23:59')
            event.end_date = datetime.strptime(f'{request.form.get("end_date")} {end_time_str}', '%Y-%m-%d %H:%M')
        else:
            event.end_date = None
        
        event.title = request.form.get('title')
        event.description = request.form.get('description')
        event.location = request.form.get('location')
        event.event_type = request.form.get('event_type')
        event.is_recurring = request.form.get('is_recurring') == 'on'
        event.recurrence_pattern = request.form.get('recurrence_pattern')
        event.status = request.form.get('status')
        event.send_reminder = request.form.get('send_reminder') == 'on'
        event.reminder_days_before = int(request.form.get('reminder_days_before', 1))
        event.countdown_enabled = request.form.get('countdown_enabled') == 'on'
        event.countdown_intervals = request.form.get('countdown_intervals')
        event.notify_on_start = request.form.get('notify_on_start') == 'on'
        event.custom_message = request.form.get('custom_message')
        event.target_attendance = int(request.form.get('target_attendance')) if request.form.get('target_attendance') else None
        
        db.session.commit()
        
        flash('Event updated successfully!', 'success')
        return redirect(url_for('events.list_events'))
    
    return render_template('events/edit.html', event=event)


@events_bp.route('/view/<int:id>')
@login_required
def view_event(id):
    event = Event.query.get_or_404(id)
    
    # Get notification history
    notifications = event.notifications.order_by(EventNotification.sent_at.desc()).all()
    
    # Get attendance for this event
    attendances = event.attendances.all()
    
    return render_template('events/view.html', 
        event=event,
        notifications=notifications,
        attendances=attendances
    )


@events_bp.route('/delete/<int:id>')
@login_required
def delete_event(id):
    event = Event.query.get_or_404(id)
    
    # Soft delete - change status to cancelled
    event.status = 'cancelled'
    db.session.commit()
    
    flash(f'Event "{event.title}" has been cancelled.', 'success')
    return redirect(url_for('events.list_events'))


@events_bp.route('/send-notification/<int:id>', methods=['POST'])
@login_required
def send_notification(id):
    """Manually send event notification"""
    event = Event.query.get_or_404(id)
    notification_type = request.form.get('notification_type', 'reminder')
    
    results = send_manual_event_notification(
        event_id=id,
        notification_type=notification_type,
        user_id=current_user.id
    )
    
    if 'error' in results:
        flash(f'Error: {results["error"]}', 'danger')
    else:
        flash(f'Notification sent to {results["sent"]} members. {results["failed"]} failed.', 'success')
    
    return redirect(url_for('events.view_event', id=id))


@events_bp.route('/calendar')
@login_required
def calendar():
    """Calendar view of events"""
    church_id = get_current_church_id()
    
    # Get month and year from query params
    year = request.args.get('year', date.today().year, type=int)
    month = request.args.get('month', date.today().month, type=int)
    
    # Get events for the month
    start_date = date(year, month, 1)
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)
    
    events = Event.query.filter(
        Event.church_id == church_id,
        Event.event_date >= datetime.combine(start_date, datetime.min.time()),
        Event.event_date < datetime.combine(end_date, datetime.min.time())
    ).all()
    
    # Group events by day
    events_by_day = {}
    for event in events:
        day = event.event_date.day
        if day not in events_by_day:
            events_by_day[day] = []
        events_by_day[day].append(event)
    
    return render_template('events/calendar.html',
        year=year,
        month=month,
        events_by_day=events_by_day
    )


@events_bp.route('/upcoming')
@login_required
def upcoming_events():
    """View upcoming events with countdown"""
    church_id = get_current_church_id()
    
    events = Event.query.filter(
        Event.church_id == church_id,
        Event.status == 'upcoming',
        Event.event_date >= datetime.now()
    ).order_by(Event.event_date).all()
    
    return render_template('events/upcoming.html', events=events)
