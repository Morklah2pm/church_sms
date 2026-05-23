"""
Scheduled Tasks for Church Bulk SMS System
Handles automatic birthday messages, event reminders, and countdown notifications
"""

from datetime import datetime, date, timedelta
from flask import current_app
from app import db, scheduler
from app.models import (
    Member, Event, EventNotification, BirthdayMessage, 
    MessageTemplate, MessageLog, Church, ServiceSchedule, ServiceReminder
)
from app.sms_utils import (
    send_birthday_messages, send_event_notification, 
    send_bulk_sms_to_members, get_sms_provider
)


def register_scheduled_tasks(app):
    """Register all scheduled tasks with the application"""
    
    # Daily birthday check - runs at 8:00 AM
    @scheduler.task('cron', id='check_birthdays', hour=8, minute=0)
    def check_birthdays():
        with app.app_context():
            process_daily_birthdays()
    
    # Event countdown check - runs every hour
    @scheduler.task('cron', id='check_event_countdowns', hour='*', minute=0)
    def check_event_countdowns():
        with app.app_context():
            process_event_countdowns()
    
    # Event start notification - runs every 15 minutes
    @scheduler.task('cron', id='check_event_starts', minute='*/15')
    def check_event_starts():
        with app.app_context():
            process_event_starts()
    
    # Daily event reminder - runs at 7:00 AM
    @scheduler.task('cron', id='daily_event_reminders', hour=7, minute=0)
    def daily_event_reminders():
        with app.app_context():
            process_daily_event_reminders()
    
    # Service schedule reminders - runs every hour
    @scheduler.task('cron', id='service_reminders', hour='*', minute=30)
    def service_reminders():
        with app.app_context():
            process_service_reminders()


def process_daily_birthdays():
    """
    Process and send birthday messages for today's birthdays
    - Sends special message to the birthday person
    - Sends notification to other members about the birthday
    """
    today = date.today()
    
    # Get birthday message configuration
    birthday_config = BirthdayMessage.query.filter_by(is_active=True).first()
    
    if not birthday_config:
        # Use default messages if no configuration exists
        celebrant_message = (
            "Happy Birthday {name}! 🎂🎉\n"
            "May God bless you abundantly on this special day and throughout the year. "
            "Wishing you joy, peace, and prosperity!\n"
            "- Your Church Family"
        )
        others_message = (
            "Dear {name},\n"
            "Today is {celebrant_name}'s birthday! 🎂\n"
            "Please join us in wishing them a blessed birthday. "
            "Send them your warm wishes!\n"
            "- Church Family"
        )
        send_to_others = True
    else:
        celebrant_message = birthday_config.celebrant_message
        others_message = birthday_config.others_message
        send_to_others = birthday_config.send_to_others
    
    # Find members with birthdays today
    celebrants = Member.query.filter(
        db.extract('month', Member.date_of_birth) == today.month,
        db.extract('day', Member.date_of_birth) == today.day,
        Member.is_active == True,
        Member.receive_sms == True
    ).all()
    
    if not celebrants:
        print(f"No birthdays today ({today})")
        return
    
    # Get all active members for notification
    all_members = Member.query.filter_by(is_active=True, receive_sms=True).all() if send_to_others else []
    
    for celebrant in celebrants:
        print(f"Processing birthday for: {celebrant.full_name}")
        
        # Send birthday messages
        results = send_birthday_messages(
            celebrant=celebrant,
            celebrant_message=celebrant_message,
            others_message=others_message,
            other_members=all_members if send_to_others else []
        )
        
        print(f"Birthday messages sent - Celebrant: {results['celebrant_sent']}, "
              f"Others notified: {results['others_sent']}")


def process_event_countdowns():
    """
    Process countdown notifications for upcoming events
    Sends notifications at configured intervals (e.g., 7 days, 3 days, 1 day before)
    """
    today = date.today()
    
    # Get events with countdown enabled
    events = Event.query.filter(
        Event.countdown_enabled == True,
        Event.status == 'upcoming',
        Event.event_date >= datetime.now()
    ).all()
    
    for event in events:
        if not event.countdown_intervals:
            continue
        
        # Parse countdown intervals (e.g., "7,3,1")
        intervals = [int(x.strip()) for x in event.countdown_intervals.split(',')]
        days_until = event.days_until_event
        
        if days_until is None or days_until < 0:
            continue
        
        # Check if we should send a countdown notification today
        if days_until in intervals:
            # Check if we already sent this notification
            existing = EventNotification.query.filter_by(
                event_id=event.id,
                notification_type='countdown',
                days_before=days_until
            ).filter(
                db.func.date(EventNotification.sent_at) == today
            ).first()
            
            if existing:
                continue
            
            # Get countdown message template
            template = MessageTemplate.query.filter_by(
                template_type='event_countdown',
                is_active=True
            ).first()
            
            if template:
                message = template.content
            else:
                message = (
                    "Dear {name},\n"
                    "Reminder: {event_title} is in {days_until} day(s)!\n"
                    "Date: {event_date}\n"
                    "Time: {event_time}\n"
                    "Location: {location}\n"
                    "Don't miss it!"
                )
            
            # Get all active members
            members = Member.query.filter_by(is_active=True, receive_sms=True).all()
            
            # Send notifications
            results = send_event_notification(
                event=event,
                members=members,
                message_template=message,
                notification_type='countdown'
            )
            
            # Log the notification
            notification = EventNotification(
                event_id=event.id,
                notification_type='countdown',
                days_before=days_until,
                recipients_count=results['sent'],
                status='sent' if results['sent'] > 0 else 'failed'
            )
            db.session.add(notification)
            db.session.commit()
            
            print(f"Countdown notification sent for {event.title} - {days_until} days before. "
                  f"Sent: {results['sent']}, Failed: {results['failed']}")


def process_event_starts():
    """
    Process notifications for events that are starting now
    Sends notification when an event begins
    """
    now = datetime.now()
    
    # Find events starting within the next 15 minutes
    start_window = now + timedelta(minutes=15)
    
    events = Event.query.filter(
        Event.notify_on_start == True,
        Event.status == 'upcoming',
        Event.event_date >= now,
        Event.event_date <= start_window
    ).all()
    
    for event in events:
        # Check if we already sent start notification
        existing = EventNotification.query.filter_by(
            event_id=event.id,
            notification_type='start'
        ).filter(
            db.func.date(EventNotification.sent_at) == now.date()
        ).first()
        
        if existing:
            continue
        
        # Get start notification template
        template = MessageTemplate.query.filter_by(
            template_type='event_start',
            is_active=True
        ).first()
        
        if template:
            message = template.content
        elif event.custom_message:
            message = event.custom_message
        else:
            message = (
                "Dear {name},\n"
                "{event_title} is starting NOW! 🎉\n"
                "Location: {location}\n"
                "Join us for this blessed event!"
            )
        
        # Get all active members
        members = Member.query.filter_by(is_active=True, receive_sms=True).all()
        
        # Send notifications
        results = send_event_notification(
            event=event,
            members=members,
            message_template=message,
            notification_type='start'
        )
        
        # Update event status
        event.status = 'ongoing'
        
        # Log the notification
        notification = EventNotification(
            event_id=event.id,
            notification_type='start',
            recipients_count=results['sent'],
            status='sent' if results['sent'] > 0 else 'failed'
        )
        db.session.add(notification)
        db.session.commit()
        
        print(f"Event start notification sent for {event.title}. "
              f"Sent: {results['sent']}, Failed: {results['failed']}")


def process_daily_event_reminders():
    """
    Process daily reminders for upcoming events
    Sends reminders based on each event's reminder_days_before setting
    """
    today = date.today()
    
    # Get events with reminders enabled
    events = Event.query.filter(
        Event.send_reminder == True,
        Event.status == 'upcoming',
        Event.event_date >= datetime.now()
    ).all()
    
    for event in events:
        days_until = event.days_until_event
        
        if days_until is None or days_until < 0:
            continue
        
        # Check if today is the reminder day
        if days_until != event.reminder_days_before:
            continue
        
        # Check if we already sent this reminder
        existing = EventNotification.query.filter_by(
            event_id=event.id,
            notification_type='reminder'
        ).filter(
            db.func.date(EventNotification.sent_at) == today
        ).first()
        
        if existing:
            continue
        
        # Get reminder template
        template = MessageTemplate.query.filter_by(
            template_type='event_reminder',
            is_active=True
        ).first()
        
        if template:
            message = template.content
        elif event.custom_message:
            message = event.custom_message
        else:
            message = (
                "Dear {name},\n"
                "Reminder: {event_title} is tomorrow!\n"
                "Date: {event_date}\n"
                "Time: {event_time}\n"
                "Location: {location}\n"
                "We look forward to seeing you there!"
            )
        
        # Get all active members
        members = Member.query.filter_by(is_active=True, receive_sms=True).all()
        
        # Send notifications
        results = send_event_notification(
            event=event,
            members=members,
            message_template=message,
            notification_type='reminder'
        )
        
        # Log the notification
        notification = EventNotification(
            event_id=event.id,
            notification_type='reminder',
            days_before=days_until,
            recipients_count=results['sent'],
            status='sent' if results['sent'] > 0 else 'failed'
        )
        db.session.add(notification)
        db.session.commit()
        
        print(f"Event reminder sent for {event.title}. "
              f"Sent: {results['sent']}, Failed: {results['failed']}")


def send_manual_birthday_messages(celebrant_id, user_id=None):
    """
    Manually trigger birthday messages for a specific member
    
    Args:
        celebrant_id: ID of the birthday person
        user_id: ID of the user triggering the send
    
    Returns:
        dict: Results of the send operation
    """
    celebrant = Member.query.get(celebrant_id)
    if not celebrant:
        return {'error': 'Member not found'}
    
    # Get birthday message configuration
    birthday_config = BirthdayMessage.query.filter_by(is_active=True).first()
    
    if not birthday_config:
        celebrant_message = (
            "Happy Birthday {name}! 🎂🎉\n"
            "May God bless you abundantly on this special day!"
        )
        others_message = (
            "Dear {name},\n"
            "Today is {celebrant_name}'s birthday! 🎂\n"
            "Please wish them a blessed birthday!"
        )
        send_to_others = True
    else:
        celebrant_message = birthday_config.celebrant_message
        others_message = birthday_config.others_message
        send_to_others = birthday_config.send_to_others
    
    # Get all active members for notification
    all_members = Member.query.filter_by(is_active=True, receive_sms=True).all() if send_to_others else []
    
    results = send_birthday_messages(
        celebrant=celebrant,
        celebrant_message=celebrant_message,
        others_message=others_message,
        other_members=all_members,
        user_id=user_id
    )
    
    return results


def process_service_reminders():
    """
    Process reminders for upcoming regular services
    Sends reminders based on service schedule settings
    """
    from datetime import timedelta
    from app.models import ServiceSchedule, ServiceReminder
    
    now = datetime.now()
    today = date.today()
    
    # Get all churches
    churches = Church.query.filter_by(is_active=True).all()
    
    for church in churches:
        # Get service schedules with reminders enabled
        schedules = ServiceSchedule.query.filter_by(
            church_id=church.id,
            send_reminder=True,
            is_active=True
        ).all()
        
        for schedule in schedules:
            # Calculate the reminder time
            reminder_time = datetime.combine(
                today,
                schedule.start_time
            ) - timedelta(hours=schedule.reminder_hours_before)
            
            # Check if it's time to send reminder (within 15 minutes window)
            if abs((now - reminder_time).total_seconds()) < 900:  # 15 minutes
                # Check if we already sent this reminder
                existing = ServiceReminder.query.filter_by(
                    church_id=church.id,
                    schedule_id=schedule.id,
                    reminder_date=today
                ).first()
                
                if existing:
                    continue
                
                # Build reminder message
                if schedule.reminder_message:
                    message = schedule.reminder_message
                else:
                    message = (
                        "Dear {name},\n"
                        "Reminder: {service_name} is in {hours} hour(s)!\n"
                        "Time: {time}\n"
                        "We look forward to seeing you there!"
                    )
                
                # Get all active members
                members = Member.query.filter_by(
                    church_id=church.id,
                    is_active=True,
                    receive_sms=True
                ).all()
                
                # Send reminders
                results = send_bulk_sms_to_members(
                    members=members,
                    message=message,
                    message_type='service_reminder'
                )
                
                # Log the reminder
                reminder = ServiceReminder(
                    church_id=church.id,
                    schedule_id=schedule.id,
                    reminder_date=today,
                    recipients_count=results['sent'],
                    status='sent' if results['sent'] > 0 else 'failed'
                )
                db.session.add(reminder)
                db.session.commit()
                
                print(f"Service reminder sent for {church.name} - {schedule.name}. "
                      f"Sent: {results['sent']}, Failed: {results['failed']}")


def send_manual_event_notification(event_id, notification_type='reminder', user_id=None):
    """
    Manually trigger event notification
    
    Args:
        event_id: ID of the event
        notification_type: Type of notification (reminder, countdown, start)
        user_id: ID of the user triggering the send
    
    Returns:
        dict: Results of the send operation
    """
    event = Event.query.get(event_id)
    if not event:
        return {'error': 'Event not found'}
    
    # Get appropriate template
    template = MessageTemplate.query.filter_by(
        template_type=f'event_{notification_type}',
        is_active=True
    ).first()
    
    if template:
        message = template.content
    elif event.custom_message:
        message = event.custom_message
    else:
        message = (
            "Dear {name},\n"
            "{event_title}\n"
            "Date: {event_date}\n"
            "Time: {event_time}\n"
            "Location: {location}\n"
            "Don't miss it!"
        )
    
    # Get all active members
    members = Member.query.filter_by(is_active=True, receive_sms=True).all()
    
    results = send_event_notification(
        event=event,
        members=members,
        message_template=message,
        notification_type=notification_type,
        user_id=user_id
    )
    
    # Log the notification
    notification = EventNotification(
        event_id=event.id,
        notification_type=notification_type,
        recipients_count=results['sent'],
        status='sent' if results['sent'] > 0 else 'failed'
    )
    db.session.add(notification)
    db.session.commit()
    
    return results
