import re
from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from flask_wtf.csrf import validate_csrf, CSRFError
from app import db
from app.models import User, Church
import email_validator

auth_bp = Blueprint('auth', __name__)

# Allowed roles for assignment (whitelist)
ALLOWED_ROLES = {'admin', 'pastor', 'secretary'}
SUPER_ADMIN_ROLES = {'super_admin'}

# Email regex for server-side validation
EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        # Validate CSRF token
        try:
            validate_csrf(request.form.get('csrf_token'))
        except CSRFError:
            flash('CSRF token validation failed. Please try again.', 'danger')
            return redirect(url_for('auth.login'))
        
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember', False)
        
        # Input validation
        if not username or not password:
            flash('Username and password are required.', 'danger')
            return redirect(url_for('auth.login'))
        
        user = User.query.filter_by(username=username).first()
        
        if user is None or not user.check_password(password):
            flash('Invalid username or password', 'danger')
            return redirect(url_for('auth.login'))
        
        if not user.is_active:
            flash('Your account has been deactivated. Please contact administrator.', 'danger')
            return redirect(url_for('auth.login'))
        
        login_user(user, remember=remember)
        
        # Store church_id in session
        if user.church_id:
            session['church_id'] = user.church_id
        
        next_page = request.args.get('next')
        if next_page:
            return redirect(next_page)
        return redirect(url_for('main.dashboard'))
    
    return render_template('auth/login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    session.pop('church_id', None)
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    # Check if any user exists - if not, allow registration of first super admin
    user_count = User.query.count()
    
    # Registration is now open to everyone
    # if user_count > 0 and not current_user.is_authenticated:
    #     flash('Registration is restricted. Please contact administrator.', 'warning')
    #     return redirect(url_for('auth.login'))
    
    if user_count > 0 and current_user.is_authenticated and current_user.role != 'super_admin':
        flash('Only super administrators can register new users.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    churches = Church.query.filter_by(is_active=True).all()
    
    if request.method == 'POST':
        # Validate CSRF token
        try:
            validate_csrf(request.form.get('csrf_token'))
        except CSRFError:
            flash('CSRF token validation failed. Please try again.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Get and sanitize inputs
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        full_name = request.form.get('full_name', '').strip()
        phone = request.form.get('phone', '').strip()
        role = request.form.get('role', 'admin')
        church_id = request.form.get('church_id')
        
        # Input length validation (matching database constraints)
        if len(username) < 3:
            flash('Username must be at least 3 characters.', 'danger')
            return redirect(url_for('auth.register'))
        
        if len(username) > 64:
            flash('Username must not exceed 64 characters.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Validate email format
        try:
            email_validator.validate_email(email)
        except email_validator.EmailNotValidError as e:
            flash(f'Invalid email format: {str(e)}', 'danger')
            return redirect(url_for('auth.register'))
        
        if len(full_name) > 128:
            flash('Full name must not exceed 128 characters.', 'danger')
            return redirect(url_for('auth.register'))
        
        if phone and len(phone) > 20:
            flash('Phone number must not exceed 20 characters.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Validate password strength
        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Check password complexity (at least one letter and one number)
        if not re.search(r'[A-Za-z]', password):
            flash('Password must contain at least one letter.', 'danger')
            return redirect(url_for('auth.register'))
        
        if not re.search(r'[0-9]', password):
            flash('Password must contain at least one number.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Passwords match validation
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Check username uniqueness
        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Check email uniqueness
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return redirect(url_for('auth.register'))
        
        # Role validation - whitelist approach
        if user_count == 0:
            # First user is always super_admin
            role = 'super_admin'
        else:
            # For subsequent users, validate role against allowed roles
            if current_user.role == 'super_admin':
                # Super admin can assign super_admin role
                allowed = ALLOWED_ROLES | SUPER_ADMIN_ROLES
            else:
                # Regular admins can only assign non-super_admin roles
                allowed = ALLOWED_ROLES
            
            if role not in allowed:
                flash('Invalid role selected.', 'danger')
                return redirect(url_for('auth.register'))
        
        # Validate church_id if provided
        if church_id:
            try:
                church_id = int(church_id)
                church = Church.query.filter_by(id=church_id, is_active=True).first()
                if not church:
                    flash('Invalid church selected or church is inactive.', 'danger')
                    return redirect(url_for('auth.register'))
            except ValueError:
                flash('Invalid church selection.', 'danger')
                return redirect(url_for('auth.register'))
        
        # Create user
        user = User(
            username=username,
            email=email,
            full_name=full_name,
            phone=phone,
            role=role,
            church_id=church_id if church_id else None,
            can_access_all_churches=(role == 'super_admin')
        )
        user.set_password(password)
        
        db.session.add(user)
        db.session.commit()
        
        flash(f'User {username} registered successfully!', 'success')
        
        if user_count == 0:
            # First user - log them in
            login_user(user)
            return redirect(url_for('main.setup'))
        
        return redirect(url_for('main.users'))
    
    return render_template('auth/register.html', churches=churches, is_first_user=(user_count == 0))


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        # Validate CSRF token
        try:
            validate_csrf(request.form.get('csrf_token'))
        except CSRFError:
            flash('CSRF token validation failed. Please try again.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if not current_user.check_password(current_password):
            flash('Current password is incorrect.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        if new_password != confirm_password:
            flash('New passwords do not match.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        # Enhanced password validation
        if len(new_password) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        if not re.search(r'[A-Za-z]', new_password):
            flash('Password must contain at least one letter.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        if not re.search(r'[0-9]', new_password):
            flash('Password must contain at least one number.', 'danger')
            return redirect(url_for('auth.change_password'))
        
        current_user.set_password(new_password)
        db.session.commit()
        
        flash('Password changed successfully!', 'success')
        return redirect(url_for('main.dashboard'))
    
    return render_template('auth/change_password.html')


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        # Validate CSRF token
        try:
            validate_csrf(request.form.get('csrf_token'))
        except CSRFError:
            flash('CSRF token validation failed. Please try again.', 'danger')
            return redirect(url_for('auth.profile'))
        
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        
        # Validate input lengths
        if len(full_name) > 128:
            flash('Full name must not exceed 128 characters.', 'danger')
            return redirect(url_for('auth.profile'))
        
        if phone and len(phone) > 20:
            flash('Phone number must not exceed 20 characters.', 'danger')
            return redirect(url_for('auth.profile'))
        
        # Validate email format
        try:
            email_validator.validate_email(email)
        except email_validator.EmailNotValidError as e:
            flash(f'Invalid email format: {str(e)}', 'danger')
            return redirect(url_for('auth.profile'))
        
        # Check if email is already taken by another user
        existing_user = User.query.filter_by(email=email).first()
        if existing_user and existing_user.id != current_user.id:
            flash('Email already registered to another user.', 'danger')
            return redirect(url_for('auth.profile'))
        
        current_user.full_name = full_name
        current_user.email = email
        current_user.phone = phone
        
        db.session.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('auth.profile'))
    
    return render_template('auth/profile.html')


@auth_bp.route('/switch-church/<int:church_id>')
@login_required
def switch_church(church_id):
    """Allow super admin to switch between churches"""
    if not current_user.can_access_all_churches:
        flash('You do not have permission to switch churches.', 'danger')
        return redirect(url_for('main.dashboard'))
    
    church = Church.query.get_or_404(church_id)
    session['church_id'] = church.id
    flash(f'Switched to {church.name}', 'success')
    return redirect(url_for('main.dashboard'))
