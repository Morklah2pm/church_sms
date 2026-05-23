from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify
from flask_login import login_required, current_user
from app import db
from app.models import Member, Church
from datetime import datetime, date
import csv
import io

members_bp = Blueprint('members', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


def generate_member_id(church_id):
    """Generate unique member ID"""
    church = Church.query.get(church_id)
    prefix = church.code if church else 'MEM'
    
    # Get the last member ID for this church
    last_member = Member.query.filter(
        Member.church_id == church_id,
        Member.member_id.like(f'{prefix}%')
    ).order_by(Member.id.desc()).first()
    
    if last_member and last_member.member_id:
        try:
            last_num = int(last_member.member_id.replace(prefix, ''))
            new_num = last_num + 1
        except ValueError:
            new_num = 1
    else:
        new_num = 1
    
    return f'{prefix}{new_num:04d}'


@members_bp.route('/')
@login_required
def list_members():
    church_id = get_current_church_id()
    
    # Get filter parameters
    gender = request.args.get('gender')
    category = request.args.get('category')
    search = request.args.get('search')
    
    query = Member.query.filter_by(church_id=church_id)
    
    if gender:
        query = query.filter_by(gender=gender)
    if category:
        query = query.filter_by(category=category)
    if search:
        query = query.filter(
            (Member.first_name.ilike(f'%{search}%')) |
            (Member.last_name.ilike(f'%{search}%')) |
            (Member.phone_number.ilike(f'%{search}%')) |
            (Member.member_id.ilike(f'%{search}%'))
        )
    
    members = query.order_by(Member.first_name).all()
    
    # Get statistics
    total = Member.query.filter_by(church_id=church_id, is_active=True).count()
    males = Member.query.filter_by(church_id=church_id, is_active=True, gender='Male').filter(Member.category != 'Child').count()
    females = Member.query.filter_by(church_id=church_id, is_active=True, gender='Female').filter(Member.category != 'Child').count()
    children = Member.query.filter_by(church_id=church_id, is_active=True, category='Child').count()
    
    return render_template('members/list.html', 
        members=members,
        total=total,
        males=males,
        females=females,
        children=children
    )


@members_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add_member():
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        # Parse date of birth
        dob_str = request.form.get('date_of_birth')
        dob = datetime.strptime(dob_str, '%Y-%m-%d').date() if dob_str else None
        
        # Parse membership date
        membership_str = request.form.get('membership_date')
        membership_date = datetime.strptime(membership_str, '%Y-%m-%d').date() if membership_str else date.today()
        
        member = Member(
            church_id=church_id,
            member_id=generate_member_id(church_id),
            first_name=request.form.get('first_name'),
            last_name=request.form.get('last_name'),
            phone_number=request.form.get('phone_number'),
            email=request.form.get('email'),
            date_of_birth=dob,
            gender=request.form.get('gender'),
            category=request.form.get('category', 'Adult'),
            marital_status=request.form.get('marital_status'),
            occupation=request.form.get('occupation'),
            address=request.form.get('address'),
            membership_date=membership_date,
            membership_type=request.form.get('membership_type', 'Member'),
            department=request.form.get('department'),
            receive_sms=request.form.get('receive_sms') == 'on',
            notes=request.form.get('notes')
        )
        
        db.session.add(member)
        db.session.commit()
        
        flash(f'Member {member.full_name} added successfully! ID: {member.member_id}', 'success')
        return redirect(url_for('members.list_members'))
    
    return render_template('members/add.html')


@members_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_member(id):
    member = Member.query.get_or_404(id)
    
    if request.method == 'POST':
        # Parse date of birth
        dob_str = request.form.get('date_of_birth')
        member.date_of_birth = datetime.strptime(dob_str, '%Y-%m-%d').date() if dob_str else None
        
        # Parse membership date
        membership_str = request.form.get('membership_date')
        member.membership_date = datetime.strptime(membership_str, '%Y-%m-%d').date() if membership_str else member.membership_date
        
        member.first_name = request.form.get('first_name')
        member.last_name = request.form.get('last_name')
        member.phone_number = request.form.get('phone_number')
        member.email = request.form.get('email')
        member.gender = request.form.get('gender')
        member.category = request.form.get('category', 'Adult')
        member.marital_status = request.form.get('marital_status')
        member.occupation = request.form.get('occupation')
        member.address = request.form.get('address')
        member.membership_type = request.form.get('membership_type', 'Member')
        member.department = request.form.get('department')
        member.receive_sms = request.form.get('receive_sms') == 'on'
        member.is_active = request.form.get('is_active') == 'on'
        member.notes = request.form.get('notes')
        
        db.session.commit()
        
        flash('Member updated successfully!', 'success')
        return redirect(url_for('members.list_members'))
    
    return render_template('members/edit.html', member=member)


@members_bp.route('/view/<int:id>')
@login_required
def view_member(id):
    member = Member.query.get_or_404(id)
    
    # Get member's attendance history
    attendances = member.attendances.order_by(db.desc('attendance_date')).limit(20).all()
    
    # Get member's contribution history
    contributions = member.contributions.order_by(db.desc('transaction_date')).limit(20).all()
    
    return render_template('members/view.html', 
        member=member,
        attendances=attendances,
        contributions=contributions
    )


@members_bp.route('/delete/<int:id>')
@login_required
def delete_member(id):
    member = Member.query.get_or_404(id)
    
    # Soft delete - just deactivate
    member.is_active = False
    db.session.commit()
    
    flash(f'Member {member.full_name} has been deactivated.', 'success')
    return redirect(url_for('members.list_members'))


@members_bp.route('/restore/<int:id>')
@login_required
def restore_member(id):
    member = Member.query.get_or_404(id)
    member.is_active = True
    db.session.commit()
    
    flash(f'Member {member.full_name} has been restored.', 'success')
    return redirect(url_for('members.list_members'))


@members_bp.route('/import', methods=['GET', 'POST'])
@login_required
def import_members():
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded', 'danger')
            return redirect(url_for('members.import_members'))
        
        file = request.files['file']
        if file.filename == '':
            flash('No file selected', 'danger')
            return redirect(url_for('members.import_members'))
        
        if not file.filename.endswith('.csv'):
            flash('Please upload a CSV file', 'danger')
            return redirect(url_for('members.import_members'))
        
        try:
            stream = io.StringIO(file.stream.read().decode('UTF-8'))
            reader = csv.DictReader(stream)
            
            imported = 0
            errors = []
            
            for row in reader:
                try:
                    # Parse date of birth
                    dob = None
                    if row.get('date_of_birth'):
                        try:
                            dob = datetime.strptime(row['date_of_birth'], '%Y-%m-%d').date()
                        except ValueError:
                            try:
                                dob = datetime.strptime(row['date_of_birth'], '%d/%m/%Y').date()
                            except ValueError:
                                pass
                    
                    member = Member(
                        church_id=church_id,
                        member_id=generate_member_id(church_id),
                        first_name=row.get('first_name', '').strip(),
                        last_name=row.get('last_name', '').strip(),
                        phone_number=row.get('phone_number', '').strip(),
                        email=row.get('email', '').strip(),
                        date_of_birth=dob,
                        gender=row.get('gender', 'Male').strip(),
                        category=row.get('category', 'Adult').strip(),
                        address=row.get('address', '').strip(),
                        receive_sms=True
                    )
                    
                    if member.first_name and member.last_name and member.phone_number:
                        db.session.add(member)
                        imported += 1
                    else:
                        errors.append(f"Row missing required fields: {row}")
                        
                except Exception as e:
                    errors.append(f"Error processing row: {str(e)}")
            
            db.session.commit()
            
            flash(f'Successfully imported {imported} members.', 'success')
            if errors:
                flash(f'{len(errors)} rows had errors.', 'warning')
                
        except Exception as e:
            flash(f'Error processing file: {str(e)}', 'danger')
        
        return redirect(url_for('members.list_members'))
    
    return render_template('members/import.html')


@members_bp.route('/export')
@login_required
def export_members():
    church_id = get_current_church_id()
    members = Member.query.filter_by(church_id=church_id).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        'Member ID', 'First Name', 'Last Name', 'Phone Number', 'Email',
        'Date of Birth', 'Gender', 'Category', 'Marital Status', 'Occupation',
        'Address', 'Membership Date', 'Membership Type', 'Department', 'Active'
    ])
    
    # Data
    for m in members:
        writer.writerow([
            m.member_id, m.first_name, m.last_name, m.phone_number, m.email,
            m.date_of_birth.strftime('%Y-%m-%d') if m.date_of_birth else '',
            m.gender, m.category, m.marital_status, m.occupation,
            m.address, m.membership_date.strftime('%Y-%m-%d') if m.membership_date else '',
            m.membership_type, m.department, 'Yes' if m.is_active else 'No'
        ])
    
    output.seek(0)
    
    from flask import Response
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment;filename=members_{date.today()}.csv'}
    )


@members_bp.route('/birthdays')
@login_required
def birthdays():
    """View members with birthdays this month"""
    church_id = get_current_church_id()
    today = date.today()
    
    # Get birthdays this month
    from sqlalchemy import extract
    
    this_month = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        extract('month', Member.date_of_birth) == today.month
    ).order_by(extract('day', Member.date_of_birth)).all()
    
    # Get today's birthdays
    todays = [m for m in this_month if m.date_of_birth.day == today.day]
    
    # Get upcoming birthdays (rest of month)
    upcoming = [m for m in this_month if m.date_of_birth.day > today.day]
    
    # Get past birthdays this month
    past = [m for m in this_month if m.date_of_birth.day < today.day]
    
    return render_template('members/birthdays.html',
        todays=todays,
        upcoming=upcoming,
        past=past,
        current_month=today.strftime('%B %Y')
    )


@members_bp.route('/api/search')
@login_required
def search_members():
    """API endpoint for member search (for autocomplete)"""
    church_id = get_current_church_id()
    query = request.args.get('q', '')
    
    if len(query) < 2:
        return jsonify([])
    
    members = Member.query.filter(
        Member.church_id == church_id,
        Member.is_active == True,
        (Member.first_name.ilike(f'%{query}%')) |
        (Member.last_name.ilike(f'%{query}%')) |
        (Member.phone_number.ilike(f'%{query}%'))
    ).limit(10).all()
    
    return jsonify([{
        'id': m.id,
        'name': m.full_name,
        'phone': m.phone_number,
        'member_id': m.member_id
    } for m in members])
