from app import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, time

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class Church(db.Model):
    __tablename__ = 'churches'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    address = db.Column(db.Text)
    city = db.Column(db.String(100))
    region = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    email = db.Column(db.String(120))
    pastor_name = db.Column(db.String(128))
    pastor_phone = db.Column(db.String(20))
    logo_path = db.Column(db.String(256))
    description = db.Column(db.Text)
    vision = db.Column(db.Text)
    mission = db.Column(db.Text)
    service_times = db.Column(db.String(200))
    bank_details = db.Column(db.Text)
    website = db.Column(db.String(200))
    is_headquarters = db.Column(db.Boolean, default=False)
    parent_church_id = db.Column(db.Integer, db.ForeignKey('churches.id'))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    subscription_plan = db.Column(db.String(50), default='free')
    subscription_status = db.Column(db.String(20), default='active')
    subscription_start = db.Column(db.Date)
    subscription_end = db.Column(db.Date)
    monthly_sms_limit = db.Column(db.Integer, default=100)
    sms_used_this_month = db.Column(db.Integer, default=0)
    subscription_amount = db.Column(db.Float, default=0.0)
    stripe_customer_id = db.Column(db.String(100))
    stripe_subscription_id = db.Column(db.String(100))
    stripe_payment_intent_id = db.Column(db.String(100))
    
    members = db.relationship('Member', backref='church', lazy='dynamic')
    events = db.relationship('Event', backref='church', lazy='dynamic')
    attendances = db.relationship('AttendanceSummary', backref='church', lazy='dynamic')
    finances = db.relationship('Finance', backref='church', lazy='dynamic')
    service_schedules = db.relationship('ServiceSchedule', backref='church', lazy='dynamic')
    branch_churches = db.relationship('Church', backref=db.backref('parent_church', remote_side=[id]))
    users = db.relationship('User', backref='church', lazy='dynamic')
    subscriptions = db.relationship('Subscription', backref='church', lazy='dynamic')
    
    @property
    def can_send_sms(self):
        if self.subscription_status != 'active':
            return False
        if self.sms_used_this_month >= self.monthly_sms_limit:
            return False
        return True
    
    @property
    def sms_remaining(self):
        return max(0, self.monthly_sms_limit - self.sms_used_this_month)
    
    def __repr__(self):
        return f'<Church {self.name}>'

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(128))
    phone = db.Column(db.String(20))
    role = db.Column(db.String(20), default='admin')
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'))
    can_access_all_churches = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<User {self.username}>'

class Member(db.Model):
    __tablename__ = 'members'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    member_id = db.Column(db.String(20), unique=True)
    first_name = db.Column(db.String(64), nullable=False)
    last_name = db.Column(db.String(64), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    email = db.Column(db.String(120))
    date_of_birth = db.Column(db.Date)
    gender = db.Column(db.String(10), nullable=False)
    category = db.Column(db.String(20), default='Adult')
    marital_status = db.Column(db.String(20))
    occupation = db.Column(db.String(100))
    address = db.Column(db.Text)
    membership_date = db.Column(db.Date, default=date.today)
    membership_type = db.Column(db.String(30), default='Member')
    department = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    receive_sms = db.Column(db.Boolean, default=True)
    notes = db.Column(db.Text)
    photo_path = db.Column(db.String(256))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    attendances = db.relationship('Attendance', backref='member', lazy='dynamic', cascade='all, delete-orphan')
    messages_received = db.relationship('MessageLog', backref='member', lazy='dynamic', cascade='all, delete-orphan')
    contributions = db.relationship('Finance', backref='member', lazy='dynamic')
    
    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"
    
    @property
    def age(self):
        if self.date_of_birth:
            today = date.today()
            return today.year - self.date_of_birth.year - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))
        return None
    
    @property
    def is_child(self):
        return self.category == 'Child' or (self.age and self.age < 13)
    
    @property
    def is_birthday_today(self):
        if self.date_of_birth:
            today = date.today()
            return (self.date_of_birth.month == today.month and self.date_of_birth.day == today.day)
        return False
    
    def __repr__(self):
        return f'<Member {self.full_name}>'

class ServiceSchedule(db.Model):
    __tablename__ = 'service_schedules'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    day_of_week = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time)
    description = db.Column(db.Text)
    send_reminder = db.Column(db.Boolean, default=True)
    reminder_hours_before = db.Column(db.Integer, default=2)
    reminder_message = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    
    @property
    def day_name(self):
        return self.DAY_NAMES[self.day_of_week] if 0 <= self.day_of_week <= 6 else 'Unknown'
    
    def __repr__(self):
        return f'<ServiceSchedule {self.name} - {self.day_name}>'

class Event(db.Model):
    __tablename__ = 'events'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    event_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime)
    location = db.Column(db.String(200))
    event_type = db.Column(db.String(50))
    is_recurring = db.Column(db.Boolean, default=False)
    recurrence_pattern = db.Column(db.String(50))
    status = db.Column(db.String(20), default='upcoming')
    send_reminder = db.Column(db.Boolean, default=True)
    reminder_days_before = db.Column(db.Integer, default=1)
    countdown_enabled = db.Column(db.Boolean, default=False)
    countdown_intervals = db.Column(db.String(100))
    notify_on_start = db.Column(db.Boolean, default=True)
    custom_message = db.Column(db.Text)
    target_attendance = db.Column(db.Integer)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    attendances = db.relationship('Attendance', backref='event', lazy='dynamic', cascade='all, delete-orphan')
    notifications = db.relationship('EventNotification', backref='event', lazy='dynamic', cascade='all, delete-orphan')
    finances = db.relationship('Finance', backref='event', lazy='dynamic')
    
    @property
    def days_until_event(self):
        if self.event_date:
            delta = self.event_date.date() - date.today()
            return delta.days
        return None
    
    @property
    def is_today(self):
        if self.event_date:
            return self.event_date.date() == date.today()
        return False
    
    def __repr__(self):
        return f'<Event {self.title}>'

class EventNotification(db.Model):
    __tablename__ = 'event_notifications'
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=False)
    notification_type = db.Column(db.String(50), nullable=False)
    days_before = db.Column(db.Integer)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    recipients_count = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    
    def __repr__(self):
        return f'<EventNotification {self.event_id} - {self.notification_type}>'

class Attendance(db.Model):
    __tablename__ = 'attendances'
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey('members.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'))
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    attendance_date = db.Column(db.Date, nullable=False, default=date.today)
    service_type = db.Column(db.String(50))
    check_in_time = db.Column(db.Time)
    check_out_time = db.Column(db.Time)
    notes = db.Column(db.Text)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('member_id', 'attendance_date', 'service_type', name='unique_attendance'),)
    
    def __repr__(self):
        return f'<Attendance {self.member_id} - {self.attendance_date}>'

class AttendanceSummary(db.Model):
    __tablename__ = 'attendance_summaries'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    attendance_date = db.Column(db.Date, nullable=False, index=True)
    service_type = db.Column(db.String(50))
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'))
    total_males = db.Column(db.Integer, default=0)
    total_females = db.Column(db.Integer, default=0)
    total_children = db.Column(db.Integer, default=0)
    total_adults = db.Column(db.Integer, default=0)
    total_youth = db.Column(db.Integer, default=0)
    total_attendance = db.Column(db.Integer, default=0)
    first_timers = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<AttendanceSummary {self.attendance_date} - Total: {self.total_attendance}>'

class FinanceCategory(db.Model):
    __tablename__ = 'finance_categories'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category_type = db.Column(db.String(20), nullable=False)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    finances = db.relationship('Finance', backref='category', lazy='dynamic')
    
    def __repr__(self):
        return f'<FinanceCategory {self.name}>'

class Finance(db.Model):
    __tablename__ = 'finances'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('finance_categories.id'), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey('members.id'))
    event_id = db.Column(db.Integer, db.ForeignKey('events.id'))
    transaction_type = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), default='GHS')
    transaction_date = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.Text)
    reference_number = db.Column(db.String(50))
    payment_method = db.Column(db.String(30))
    receipt_number = db.Column(db.String(50))
    is_verified = db.Column(db.Boolean, default=False)
    verified_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    verified_at = db.Column(db.DateTime)
    notes = db.Column(db.Text)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Finance {self.transaction_type} - {self.amount}>'

class FinanceSummary(db.Model):
    __tablename__ = 'finance_summaries'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    period_type = db.Column(db.String(20), nullable=False)
    period_start = db.Column(db.Date, nullable=False)
    period_end = db.Column(db.Date, nullable=False)
    total_offerings = db.Column(db.Float, default=0.0)
    total_tithes = db.Column(db.Float, default=0.0)
    total_seeds = db.Column(db.Float, default=0.0)
    total_project_offerings = db.Column(db.Float, default=0.0)
    total_other_income = db.Column(db.Float, default=0.0)
    total_income = db.Column(db.Float, default=0.0)
    total_expenses = db.Column(db.Float, default=0.0)
    net_balance = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<FinanceSummary {self.period_type} - {self.period_start} to {self.period_end}>'

class MessageTemplate(db.Model):
    __tablename__ = 'message_templates'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    template_type = db.Column(db.String(50), nullable=False)
    content = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    variables = db.Column(db.String(200))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<MessageTemplate {self.name}>'

class MessageLog(db.Model):
    __tablename__ = 'message_logs'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'))
    member_id = db.Column(db.Integer, db.ForeignKey('members.id'))
    phone_number = db.Column(db.String(20), nullable=False)
    message_content = db.Column(db.Text, nullable=False)
    message_type = db.Column(db.String(50))
    status = db.Column(db.String(20), default='pending')
    api_response = db.Column(db.Text)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    delivered_at = db.Column(db.DateTime)
    cost = db.Column(db.Float, default=0.0)
    sent_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    
    def __repr__(self):
        return f'<MessageLog {self.phone_number} - {self.status}>'

class BirthdayMessage(db.Model):
    __tablename__ = 'birthday_messages'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'))
    celebrant_message = db.Column(db.Text, nullable=False)
    others_message = db.Column(db.Text, nullable=False)
    send_to_others = db.Column(db.Boolean, default=True)
    send_time = db.Column(db.Time, default=time(8, 0))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<BirthdayMessage {self.id}>'

class SMSSettings(db.Model):
    __tablename__ = 'sms_settings'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'))
    provider = db.Column(db.String(50), default='africas_talking')
    api_key = db.Column(db.String(256))
    api_secret = db.Column(db.String(256))
    sender_id = db.Column(db.String(20))
    username = db.Column(db.String(100))
    api_url = db.Column(db.String(500))
    is_active = db.Column(db.Boolean, default=True)
    balance = db.Column(db.Float, default=0.0)
    last_balance_check = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<SMSSettings {self.provider}>'

class ServiceReminder(db.Model):
    __tablename__ = 'service_reminders'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    schedule_id = db.Column(db.Integer, db.ForeignKey('service_schedules.id'), nullable=False)
    reminder_date = db.Column(db.Date, nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    recipients_count = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    
    def __repr__(self):
        return f'<ServiceReminder {self.schedule_id} - {self.reminder_date}>'

class Subscription(db.Model):
    __tablename__ = 'subscriptions'
    id = db.Column(db.Integer, primary_key=True)
    church_id = db.Column(db.Integer, db.ForeignKey('churches.id'), nullable=False)
    plan = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), default='GHS')
    payment_method = db.Column(db.String(50))
    reference = db.Column(db.String(100))
    status = db.Column(db.String(20), default='pending')
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    sms_included = db.Column(db.Integer, default=100)
    notes = db.Column(db.Text)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    PLANS = {
        'free': {'name': 'Free', 'price': 0, 'sms': 100, 'features': ['Basic features', '100 SMS/month']},
        'basic': {'name': 'Basic', 'price': 50, 'sms': 500, 'features': ['All free features', '500 SMS/month', 'Email support']},
        'premium': {'name': 'Premium', 'price': 100, 'sms': 1500, 'features': ['All basic features', '1500 SMS/month', 'Priority support', 'Custom branding']}
    }
    
    @property
    def plan_name(self):
        return self.PLANS.get(self.plan, {}).get('name', 'Unknown')
    
    def __repr__(self):
        return f'<Subscription {self.church_id} - {self.plan}>'

DEFAULT_FINANCE_CATEGORIES = [
    {'name': 'Offerings', 'category_type': 'income', 'description': 'Regular church offerings'},
    {'name': 'Tithes', 'category_type': 'income', 'description': 'Member tithes (10% of income)'},
    {'name': 'Seeds', 'category_type': 'income', 'description': 'Seed offerings and donations'},
    {'name': 'Project Offerings', 'category_type': 'income', 'description': 'Special project contributions'},
    {'name': 'First Fruits', 'category_type': 'income', 'description': 'First fruits offerings'},
    {'name': 'Thanksgiving', 'category_type': 'income', 'description': 'Thanksgiving offerings'},
    {'name': 'Donations', 'category_type': 'income', 'description': 'General donations'},
    {'name': 'Other Income', 'category_type': 'income', 'description': 'Miscellaneous income'},
    {'name': 'Utilities', 'category_type': 'expense', 'description': 'Electricity, water, internet'},
    {'name': 'Rent', 'category_type': 'expense', 'description': 'Building rent'},
    {'name': 'Salaries', 'category_type': 'expense', 'description': 'Staff salaries'},
    {'name': 'Equipment', 'category_type': 'expense', 'description': 'Equipment purchases'},
    {'name': 'Maintenance', 'category_type': 'expense', 'description': 'Building and equipment maintenance'},
    {'name': 'Welfare', 'category_type': 'expense', 'description': 'Member welfare and support'},
    {'name': 'Events', 'category_type': 'expense', 'description': 'Event expenses'},
    {'name': 'Transport', 'category_type': 'expense', 'description': 'Transportation costs'},
    {'name': 'Supplies', 'category_type': 'expense', 'description': 'Office and church supplies'},
    {'name': 'Other Expenses', 'category_type': 'expense', 'description': 'Miscellaneous expenses'},
]

def init_default_categories():
    for cat_data in DEFAULT_FINANCE_CATEGORIES:
        existing = FinanceCategory.query.filter_by(name=cat_data['name']).first()
        if not existing:
            category = FinanceCategory(**cat_data)
            db.session.add(category)
    db.session.commit()