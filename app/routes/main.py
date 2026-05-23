from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify
from flask_login import login_required, current_user
from app import db
from app.models import (
    Church, Member, Event, Attendance, AttendanceSummary, 
    Finance, FinanceCategory, FinanceSummary, User, ServiceSchedule,
    MessageLog, Subscription, init_default_categories
)
from datetime import datetime, date, timedelta
from sqlalchemy import func, extract
import stripe
from app.stripe_utils import (
    init_stripe, get_stripe_publishable_key, 
    create_stripe_checkout_session, verify_checkout_session, 
    handle_successful_payment
)

main_bp = Blueprint('main', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


@main_bp.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('auth.login'))


@main_bp.route('/setup', methods=['GET', 'POST'])
@login_required
def setup():
    """Initial setup - create first church"""
    if Church.query.count() > 0:
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        church = Church(
            name=request.form.get('name'),
            code=request.form.get('code', 'HQ').upper(),
            address=request.form.get('address'),
            city=request.form.get('city'),
            region=request.form.get('region'),
            phone=request.form.get('phone'),
            email=request.form.get('email'),
            pastor_name=request.form.get('pastor_name'),
            pastor_phone=request.form.get('pastor_phone'),
            is_headquarters=True
        )
        
        db.session.add(church)
        db.session.commit()
        
        # Update current user's church
        current_user.church_id = church.id
        db.session.commit()
        
        # Initialize default finance categories
        init_default_categories()
        
        # Create default service schedules
        default_schedules = [
            {'name': 'Tuesday Evening Service', 'day_of_week': 1, 'start_time': '19:00', 'end_time': '21:00'},
            {'name': 'Friday Evening Service', 'day_of_week': 4, 'start_time': '19:00', 'end_time': '21:00'},
            {'name': 'Sunday Service', 'day_of_week': 6, 'start_time': '07:00', 'end_time': '10:00'},
        ]
        
        for sched in default_schedules:
            schedule = ServiceSchedule(
                church_id=church.id,
                name=sched['name'],
                day_of_week=sched['day_of_week'],
                start_time=datetime.strptime(sched['start_time'], '%H:%M').time(),
                end_time=datetime.strptime(sched['end_time'], '%H:%M').time(),
                send_reminder=True,
                reminder_hours_before=2
            )
            db.session.add(schedule)
        
        db.session.commit()
        
        session['church_id'] = church.id
        flash('Church setup completed successfully!', 'success')
        return redirect(url_for('main.dashboard'))
    
    return render_template('setup.html')


@main_bp.route('/dashboard')
@login_required
def dashboard():
    church_id = get_current_church_id()
    
    if not church_id:
        churches = Church.query.filter_by(is_active=True).all()
        if churches:
            session['church_id'] = churches[0].id
            church_id = churches[0].id
        else:
            return redirect(url_for('main.setup'))
    
    church = Church.query.get(church_id)
    today = date.today()
    
    # Get statistics
    total_members = Member.query.filter_by(church_id=church_id, is_active=True).count()
    total_males = Member.query.filter_by(church_id=church_id, is_active=True, gender='Male').filter(Member.category != 'Child').count()
    total_females = Member.query.filter_by(church_id=church_id, is_active=True, gender='Female').filter(Member.category != 'Child').count()
    total_children = Member.query.filter_by(church_id=church_id, is_active=True, category='Child').count()
    
    # Today's birthdays
    todays_birthdays = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        extract('month', Member.date_of_birth) == today.month,
        extract('day', Member.date_of_birth) == today.day
    ).all()
    
    # Upcoming events (next 7 days)
    upcoming_events = Event.query.filter(
        Event.church_id == church_id,
        Event.status == 'upcoming',
        Event.event_date >= datetime.now(),
        Event.event_date <= datetime.now() + timedelta(days=7)
    ).order_by(Event.event_date).limit(5).all()
    
    # This month's finances
    month_start = today.replace(day=1)
    month_finances = Finance.query.filter(
        Finance.church_id == church_id,
        Finance.transaction_date >= month_start,
        Finance.transaction_date <= today
    ).all()
    
    total_income = sum(f.amount for f in month_finances if f.transaction_type == 'income')
    total_expenses = sum(f.amount for f in month_finances if f.transaction_type == 'expense')
    
    # Recent attendance
    recent_attendance = AttendanceSummary.query.filter_by(
        church_id=church_id
    ).order_by(AttendanceSummary.attendance_date.desc()).limit(5).all()
    
    # Messages sent today
    messages_today = MessageLog.query.filter(
        MessageLog.church_id == church_id,
        func.date(MessageLog.sent_at) == today
    ).count()
    
    # Get all churches for super admin
    all_churches = []
    if current_user.can_access_all_churches:
        all_churches = Church.query.filter_by(is_active=True).all()
    
    return render_template('dashboard.html',
        church=church,
        total_members=total_members,
        total_males=total_males,
        total_females=total_females,
        total_children=total_children,
        todays_birthdays=todays_birthdays,
        upcoming_events=upcoming_events,
        total_income=total_income,
        total_expenses=total_expenses,
        recent_attendance=recent_attendance,
        messages_today=messages_today,
        all_churches=all_churches
    )


@main_bp.route('/churches')
@login_required
def churches():
    if not current_user.can_access_all_churches:
        flash('You do not have permission to view all churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    churches = Church.query.all()
    return render_template('churches/list.html', churches=churches)


@main_bp.route('/churches/add', methods=['GET', 'POST'])
@login_required
def add_church():
    if not current_user.can_access_all_churches:
        flash('You do not have permission to add churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    parent_churches = Church.query.filter_by(is_active=True).all()
    
    if request.method == 'POST':
        church = Church(
            name=request.form.get('name'),
            code=request.form.get('code').upper(),
            address=request.form.get('address'),
            city=request.form.get('city'),
            region=request.form.get('region'),
            phone=request.form.get('phone'),
            email=request.form.get('email'),
            pastor_name=request.form.get('pastor_name'),
            pastor_phone=request.form.get('pastor_phone'),
            parent_church_id=request.form.get('parent_church_id') or None,
            is_headquarters=False
        )
        
        db.session.add(church)
        db.session.commit()
        
        # Create default service schedules for new church
        default_schedules = [
            {'name': 'Tuesday Evening Service', 'day_of_week': 1, 'start_time': '19:00', 'end_time': '21:00'},
            {'name': 'Friday Evening Service', 'day_of_week': 4, 'start_time': '19:00', 'end_time': '21:00'},
            {'name': 'Sunday Service', 'day_of_week': 6, 'start_time': '07:00', 'end_time': '10:00'},
        ]
        
        for sched in default_schedules:
            schedule = ServiceSchedule(
                church_id=church.id,
                name=sched['name'],
                day_of_week=sched['day_of_week'],
                start_time=datetime.strptime(sched['start_time'], '%H:%M').time(),
                end_time=datetime.strptime(sched['end_time'], '%H:%M').time(),
                send_reminder=True,
                reminder_hours_before=2
            )
            db.session.add(schedule)
        
        db.session.commit()
        
        flash(f'Church {church.name} added successfully!', 'success')
        return redirect(url_for('main.churches'))
    
    return render_template('churches/add.html', parent_churches=parent_churches)


@main_bp.route('/churches/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_church(id):
    if not current_user.can_access_all_churches:
        flash('You do not have permission to edit churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church = Church.query.get_or_404(id)
    parent_churches = Church.query.filter(Church.id != id, Church.is_active == True).all()
    
    if request.method == 'POST':
        church.name = request.form.get('name')
        church.code = request.form.get('code').upper()
        church.address = request.form.get('address')
        church.city = request.form.get('city')
        church.region = request.form.get('region')
        church.phone = request.form.get('phone')
        church.email = request.form.get('email')
        church.pastor_name = request.form.get('pastor_name')
        church.pastor_phone = request.form.get('pastor_phone')
        church.parent_church_id = request.form.get('parent_church_id') or None
        church.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        flash('Church updated successfully!', 'success')
        return redirect(url_for('main.churches'))
    
    return render_template('churches/edit.html', church=church, parent_churches=parent_churches)


@main_bp.route('/churches/<int:id>/activate')
@login_required
def activate_church(id):
    """Activate a church"""
    if not current_user.can_access_all_churches:
        flash('You do not have permission to manage churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church = Church.query.get_or_404(id)
    church.is_active = True
    db.session.commit()
    flash(f'Church {church.name} activated successfully!', 'success')
    return redirect(url_for('main.churches'))


@main_bp.route('/churches/<int:id>/deactivate')
@login_required
def deactivate_church(id):
    """Deactivate a church"""
    if not current_user.can_access_all_churches:
        flash('You do not have permission to manage churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church = Church.query.get_or_404(id)
    church.is_active = False
    db.session.commit()
    flash(f'Church {church.name} deactivated successfully!', 'success')
    return redirect(url_for('main.churches'))


@main_bp.route('/users')
@login_required
def users():
    if current_user.role not in ['super_admin', 'admin']:
        flash('You do not have permission to view users.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church_id = get_current_church_id()
    
    if current_user.can_access_all_churches:
        users = User.query.all()
    else:
        users = User.query.filter_by(church_id=church_id).all()
    
    churches = Church.query.filter_by(is_active=True).all()
    return render_template('users/list.html', users=users, churches=churches)


@main_bp.route('/users/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_user(id):
    if current_user.role not in ['super_admin', 'admin']:
        flash('You do not have permission to edit users.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    user = User.query.get_or_404(id)
    churches = Church.query.filter_by(is_active=True).all()
    
    if request.method == 'POST':
        user.full_name = request.form.get('full_name')
        user.email = request.form.get('email')
        user.phone = request.form.get('phone')
        user.role = request.form.get('role')
        user.church_id = request.form.get('church_id') or None
        user.is_active = request.form.get('is_active') == 'on'
        user.can_access_all_churches = request.form.get('can_access_all_churches') == 'on'
        
        # Reset password if provided
        new_password = request.form.get('new_password')
        if new_password:
            user.set_password(new_password)
        
        db.session.commit()
        flash('User updated successfully!', 'success')
        return redirect(url_for('main.users'))
    
    return render_template('users/edit.html', user=user, churches=churches)


@main_bp.route('/users/delete/<int:id>')
@login_required
def delete_user(id):
    if current_user.role != 'super_admin':
        flash('Only super administrators can delete users.', 'danger')
        return redirect(url_for('main.users'))
    
    if current_user.id == id:
        flash('You cannot delete your own account.', 'danger')
        return redirect(url_for('main.users'))
    
    user = User.query.get_or_404(id)
    db.session.delete(user)
    db.session.commit()
    
    flash('User deleted successfully!', 'success')
    return redirect(url_for('main.users'))


@main_bp.route('/service-schedules')
@login_required
def service_schedules():
    church_id = get_current_church_id()
    schedules = ServiceSchedule.query.filter_by(church_id=church_id).all()
    return render_template('schedules/list.html', schedules=schedules)


@main_bp.route('/service-schedules/add', methods=['GET', 'POST'])
@login_required
def add_service_schedule():
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        schedule = ServiceSchedule(
            church_id=church_id,
            name=request.form.get('name'),
            day_of_week=int(request.form.get('day_of_week')),
            start_time=datetime.strptime(request.form.get('start_time'), '%H:%M').time(),
            end_time=datetime.strptime(request.form.get('end_time'), '%H:%M').time() if request.form.get('end_time') else None,
            description=request.form.get('description'),
            send_reminder=request.form.get('send_reminder') == 'on',
            reminder_hours_before=int(request.form.get('reminder_hours_before', 2)),
            reminder_message=request.form.get('reminder_message')
        )
        
        db.session.add(schedule)
        db.session.commit()
        
        flash('Service schedule added successfully!', 'success')
        return redirect(url_for('main.service_schedules'))
    
    return render_template('schedules/add.html')


@main_bp.route('/service-schedules/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_service_schedule(id):
    schedule = ServiceSchedule.query.get_or_404(id)
    
    if request.method == 'POST':
        schedule.name = request.form.get('name')
        schedule.day_of_week = int(request.form.get('day_of_week'))
        schedule.start_time = datetime.strptime(request.form.get('start_time'), '%H:%M').time()
        schedule.end_time = datetime.strptime(request.form.get('end_time'), '%H:%M').time() if request.form.get('end_time') else None
        schedule.description = request.form.get('description')
        schedule.send_reminder = request.form.get('send_reminder') == 'on'
        schedule.reminder_hours_before = int(request.form.get('reminder_hours_before', 2))
        schedule.reminder_message = request.form.get('reminder_message')
        schedule.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        flash('Service schedule updated successfully!', 'success')
        return redirect(url_for('main.service_schedules'))
    
    return render_template('schedules/edit.html', schedule=schedule)


@main_bp.route('/service-schedules/delete/<int:id>')
@login_required
def delete_service_schedule(id):
    schedule = ServiceSchedule.query.get_or_404(id)
    db.session.delete(schedule)
    db.session.commit()
    
    flash('Service schedule deleted successfully!', 'success')
    return redirect(url_for('main.service_schedules'))


# API endpoints for charts
@main_bp.route('/api/attendance-chart')
@login_required
def attendance_chart_data():
    """Get attendance data for charts"""
    church_id = get_current_church_id()
    period = request.args.get('period', 'month')  # week, month, year
    
    today = date.today()
    
    if period == 'week':
        start_date = today - timedelta(days=7)
    elif period == 'month':
        start_date = today - timedelta(days=30)
    else:
        start_date = today - timedelta(days=365)
    
    summaries = AttendanceSummary.query.filter(
        AttendanceSummary.church_id == church_id,
        AttendanceSummary.attendance_date >= start_date
    ).order_by(AttendanceSummary.attendance_date).all()
    
    data = {
        'labels': [s.attendance_date.strftime('%Y-%m-%d') for s in summaries],
        'datasets': [
            {
                'label': 'Males',
                'data': [s.total_males for s in summaries],
                'backgroundColor': 'rgba(54, 162, 235, 0.5)',
                'borderColor': 'rgba(54, 162, 235, 1)',
            },
            {
                'label': 'Females',
                'data': [s.total_females for s in summaries],
                'backgroundColor': 'rgba(255, 99, 132, 0.5)',
                'borderColor': 'rgba(255, 99, 132, 1)',
            },
            {
                'label': 'Children',
                'data': [s.total_children for s in summaries],
                'backgroundColor': 'rgba(75, 192, 192, 0.5)',
                'borderColor': 'rgba(75, 192, 192, 1)',
            },
            {
                'label': 'Total',
                'data': [s.total_attendance for s in summaries],
                'backgroundColor': 'rgba(153, 102, 255, 0.5)',
                'borderColor': 'rgba(153, 102, 255, 1)',
            }
        ]
    }
    
    return jsonify(data)


@main_bp.route('/api/finance-chart')
@login_required
def finance_chart_data():
    """Get finance data for charts"""
    church_id = get_current_church_id()
    period = request.args.get('period', 'month')
    
    today = date.today()
    
    if period == 'week':
        start_date = today - timedelta(days=7)
    elif period == 'month':
        start_date = today - timedelta(days=30)
    else:
        start_date = today - timedelta(days=365)
    
    # Get income by category
    income_categories = db.session.query(
        FinanceCategory.name,
        func.sum(Finance.amount).label('total')
    ).join(Finance).filter(
        Finance.church_id == church_id,
        Finance.transaction_type == 'income',
        Finance.transaction_date >= start_date
    ).group_by(FinanceCategory.name).all()
    
    # Get expenses by category
    expense_categories = db.session.query(
        FinanceCategory.name,
        func.sum(Finance.amount).label('total')
    ).join(Finance).filter(
        Finance.church_id == church_id,
        Finance.transaction_type == 'expense',
        Finance.transaction_date >= start_date
    ).group_by(FinanceCategory.name).all()
    
    data = {
        'income': {
            'labels': [c[0] for c in income_categories],
            'data': [float(c[1]) for c in income_categories]
        },
        'expenses': {
            'labels': [c[0] for c in expense_categories],
            'data': [float(c[1]) for c in expense_categories]
        }
    }
    
    return jsonify(data)


@main_bp.route('/api/growth-chart')
@login_required
def growth_chart_data():
    """Get church growth data for charts"""
    church_id = get_current_church_id()
    
    # Get member count by month for the past year
    today = date.today()
    start_date = today - timedelta(days=365)
    
    # Group members by month of joining
    monthly_growth = db.session.query(
        func.strftime('%Y-%m', Member.membership_date).label('month'),
        func.count(Member.id).label('count')
    ).filter(
        Member.church_id == church_id,
        Member.membership_date >= start_date
    ).group_by('month').order_by('month').all()
    
    # Calculate cumulative growth
    total_before = Member.query.filter(
        Member.church_id == church_id,
        Member.membership_date < start_date
    ).count()
    
    cumulative = total_before
    cumulative_data = []
    
    for month, count in monthly_growth:
        cumulative += count
        cumulative_data.append(cumulative)
    
    data = {
        'labels': [m[0] for m in monthly_growth],
        'datasets': [
            {
                'label': 'New Members',
                'data': [m[1] for m in monthly_growth],
                'backgroundColor': 'rgba(75, 192, 192, 0.5)',
                'borderColor': 'rgba(75, 192, 192, 1)',
                'type': 'bar'
            },
            {
                'label': 'Total Members',
                'data': cumulative_data,
                'backgroundColor': 'rgba(54, 162, 235, 0.2)',
                'borderColor': 'rgba(54, 162, 235, 1)',
                'type': 'line',
                'fill': True
            }
        ]
    }
    
    return jsonify(data)


@main_bp.route('/reports')
@login_required
def reports():
    """Reports dashboard"""
    church_id = get_current_church_id()
    church = Church.query.get(church_id)
    return render_template('reports/index.html', church=church)


@main_bp.route('/church-profile', methods=['GET', 'POST'])
@main_bp.route('/church-profile/<int:id>', methods=['GET', 'POST'])
@login_required
def church_profile(id=None):
    """Church profile - update church information"""
    # If ID is provided and user can access all churches, use that church
    if id and current_user.can_access_all_churches:
        church = Church.query.get_or_404(id)
    else:
        church_id = get_current_church_id()
        church = Church.query.get_or_404(church_id)
    
    # For super admin viewing another church, only allow GET
    if id and id != get_current_church_id() and current_user.can_access_all_churches:
        if request.method == 'POST':
            flash('Cannot edit other churches from this view.', 'danger')
            return redirect(url_for('main.churches'))
    
    if request.method == 'POST':
        church.name = request.form.get('name')
        church.address = request.form.get('address')
        church.city = request.form.get('city')
        church.region = request.form.get('region')
        church.phone = request.form.get('phone')
        church.email = request.form.get('email')
        church.pastor_name = request.form.get('pastor_name')
        church.pastor_phone = request.form.get('pastor_phone')
        church.description = request.form.get('description')
        church.vision = request.form.get('vision')
        church.mission = request.form.get('mission')
        church.service_times = request.form.get('service_times')
        church.bank_details = request.form.get('bank_details')
        church.website = request.form.get('website')
        
        db.session.commit()
        flash('Church profile updated successfully!', 'success')
        return redirect(url_for('main.church_profile'))
    
    return render_template('church/profile.html', church=church)


@main_bp.route('/subscription', methods=['GET', 'POST'])
@login_required
def subscription():
    """Subscription management"""
    church_id = get_current_church_id()
    church = Church.query.get_or_404(church_id)
    
    # Get subscription history
    subscriptions = Subscription.query.filter_by(church_id=church_id).order_by(Subscription.created_at.desc()).all()
    
    if request.method == 'POST':
        # Record new subscription payment
        plan = request.form.get('plan')
        amount = float(request.form.get('amount'))
        payment_method = request.form.get('payment_method')
        reference = request.form.get('reference')
        start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%d').date()
        
        # Calculate end date (1 month)
        if start_date.month == 12:
            end_date = start_date.replace(year=start_date.year + 1, month=1)
        else:
            end_date = start_date.replace(month=start_date.month + 1)
        
        # Get SMS limit for plan
        plan_info = Subscription.PLANS.get(plan, {})
        sms_included = plan_info.get('sms', 100)
        
        # Create subscription record
        sub = Subscription(
            church_id=church_id,
            plan=plan,
            amount=amount,
            payment_method=payment_method,
            reference=reference,
            status='completed',
            start_date=start_date,
            end_date=end_date,
            sms_included=sms_included,
            recorded_by=current_user.id
        )
        db.session.add(sub)
        
        # Update church subscription
        church.subscription_plan = plan
        church.subscription_status = 'active'
        church.subscription_start = start_date
        church.subscription_end = end_date
        church.monthly_sms_limit = sms_included
        church.subscription_amount = amount
        church.sms_used_this_month = 0  # Reset for new month
        
        db.session.commit()
        flash(f'Subscription updated to {plan.title()} plan!', 'success')
        return redirect(url_for('main.subscription'))
    
    return render_template('church/subscription.html', 
                          church=church, 
                          subscriptions=subscriptions,
                          plans=Subscription.PLANS)


@main_bp.route('/subscription/manage/<int:id>', methods=['GET', 'POST'])
@login_required
def manage_subscription(id):
    """Super admin can manage any church's subscription"""
    if not current_user.can_access_all_churches:
        flash('You do not have permission to manage subscriptions.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church = Church.query.get_or_404(id)
    subscriptions = Subscription.query.filter_by(church_id=id).order_by(Subscription.created_at.desc()).all()
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'activate':
            church.subscription_status = 'active'
            church.subscription_start = date.today()
            flash('Subscription activated!', 'success')
        elif action == 'suspend':
            church.subscription_status = 'suspended'
            flash('Subscription suspended!', 'warning')
        elif action == 'expire':
            church.subscription_status = 'expired'
            flash('Subscription expired!', 'danger')
        elif action == 'update_limit':
            church.monthly_sms_limit = int(request.form.get('sms_limit'))
            flash('SMS limit updated!', 'success')
        
        db.session.commit()
        return redirect(url_for('main.manage_subscription', id=id))
    
    return render_template('church/manage_subscription.html',
                          church=church,
                          subscriptions=subscriptions,
                          plans=Subscription.PLANS)


# ==================== STRIPE PAYMENT ROUTES ====================

@main_bp.route('/subscription/checkout/<plan>')
@login_required
def subscription_checkout(plan):
    """Create Stripe checkout session for subscription"""
    church_id = get_current_church_id()
    church = Church.query.get_or_404(church_id)
    
    # Validate plan
    if plan not in Subscription.PLANS:
        flash('Invalid plan selected.', 'danger')
        return redirect(url_for('main.subscription'))
    
    # Get checkout URL
    checkout_url = create_stripe_checkout_session(church, plan)
    
    if checkout_url:
        return redirect(checkout_url)
    else:
        flash('Unable to create payment session. Please try again.', 'danger')
        return redirect(url_for('main.subscription'))


@main_bp.route('/subscription/success')
@login_required
def subscription_success():
    """Handle successful payment"""
    session_id = request.args.get('session_id')
    plan = request.args.get('plan')
    
    if not session_id:
        flash('Invalid session.', 'danger')
        return redirect(url_for('main.subscription'))
    
    # Verify the session
    session = verify_checkout_session(session_id)
    
    if session and session.payment_status == 'paid':
        # Handle the successful payment
        if handle_successful_payment(session):
            flash(f'Successfully subscribed to {plan.title()} plan!', 'success')
        else:
            flash('Payment received but unable to update subscription. Please contact support.', 'warning')
    else:
        flash('Payment verification failed.', 'danger')
    
    return redirect(url_for('main.subscription'))


@main_bp.route('/subscription/cancel')
@login_required
def subscription_cancel():
    """Handle cancelled payment"""
    flash('Payment was cancelled.', 'warning')
    return redirect(url_for('main.subscription'))


@main_bp.route('/webhook/stripe', methods=['POST'])
def stripe_webhook():
    """Handle Stripe webhook events"""
    payload = request.data
    sig_header = request.headers.get('Stripe-Signature')
    
    try:
        from flask import current_app
        webhook_secret = current_app.config.get('STRIPE_WEBHOOK_SECRET')
        
        if webhook_secret and sig_header:
            # Verify webhook signature
            event = stripe.Webhook.construct_event(
                payload, sig_header, webhook_secret
            )
        else:
            # For testing without webhook signature
            import json
            event = json.loads(payload)
        
        # Handle the event
        from app.stripe_utils import handle_successful_payment, handle_subscription_cancelled, handle_subscription_updated
        
        if event['type'] == 'checkout.session.completed':
            session = event['data']['object']
            handle_successful_payment(session)
        
        elif event['type'] == 'customer.subscription.deleted':
            subscription = event['data']['object']
            handle_subscription_cancelled(subscription.id)
        
        elif event['type'] == 'customer.subscription.updated':
            subscription = event['data']['object']
            handle_subscription_updated(subscription)
        
        elif event['type'] == 'invoice.payment_failed':
            invoice = event['data']['object']
            # Handle failed payment
            subscription_id = invoice.get('subscription')
            if subscription_id:
                church = Church.query.filter_by(stripe_subscription_id=subscription_id).first()
                if church:
                    church.subscription_status = 'past_due'
                    db.session.commit()
        
        return '', 200
    
    except ValueError as e:
        # Invalid payload
        print(f'Webhook error: {e}')
        return 'Invalid payload', 400
    except stripe.error.SignatureVerificationError as e:
        # Invalid signature
        print(f'Webhook signature error: {e}')
        return 'Invalid signature', 400
    except Exception as e:
        print(f'Webhook error: {e}')
        return 'Webhook error', 500


# ==================== STRIPE PAYMENT ROUTES END ====================
