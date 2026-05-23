from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify
from flask_login import login_required, current_user
from app import db
from app.models import Attendance, AttendanceSummary, Member, Event, ServiceSchedule
from datetime import datetime, date, timedelta
from sqlalchemy import func, extract

attendance_bp = Blueprint('attendance', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


@attendance_bp.route('/')
@login_required
def list_attendance():
    church_id = get_current_church_id()
    
    # Get filter parameters
    attendance_date = request.args.get('date')
    service_type = request.args.get('service_type')
    
    if attendance_date:
        filter_date = datetime.strptime(attendance_date, '%Y-%m-%d').date()
    else:
        filter_date = date.today()
    
    query = AttendanceSummary.query.filter_by(church_id=church_id)
    
    if attendance_date:
        query = query.filter_by(attendance_date=filter_date)
    if service_type:
        query = query.filter_by(service_type=service_type)
    
    summaries = query.order_by(AttendanceSummary.attendance_date.desc()).limit(30).all()
    
    # Get service types for filter
    service_schedules = ServiceSchedule.query.filter_by(church_id=church_id, is_active=True).all()
    
    return render_template('attendance/list.html', 
        summaries=summaries,
        service_schedules=service_schedules,
        filter_date=filter_date
    )


@attendance_bp.route('/record', methods=['GET', 'POST'])
@login_required
def record_attendance():
    """Record attendance summary (quick entry)"""
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        attendance_date_str = request.form.get('attendance_date')
        attendance_date = datetime.strptime(attendance_date_str, '%Y-%m-%d').date() if attendance_date_str else date.today()
        service_type = request.form.get('service_type')
        
        # Check if summary already exists
        existing = AttendanceSummary.query.filter_by(
            church_id=church_id,
            attendance_date=attendance_date,
            service_type=service_type
        ).first()
        
        if existing:
            # Update existing
            summary = existing
        else:
            # Create new
            summary = AttendanceSummary(
                church_id=church_id,
                attendance_date=attendance_date,
                service_type=service_type
            )
        
        summary.total_males = int(request.form.get('total_males', 0))
        summary.total_females = int(request.form.get('total_females', 0))
        summary.total_children = int(request.form.get('total_children', 0))
        summary.total_adults = summary.total_males + summary.total_females
        summary.total_attendance = summary.total_adults + summary.total_children
        summary.first_timers = int(request.form.get('first_timers', 0))
        summary.notes = request.form.get('notes')
        summary.recorded_by = current_user.id
        
        if not existing:
            db.session.add(summary)
        
        db.session.commit()
        
        flash('Attendance recorded successfully!', 'success')
        return redirect(url_for('attendance.list_attendance'))
    
    # Get service schedules
    service_schedules = ServiceSchedule.query.filter_by(church_id=church_id, is_active=True).all()
    
    return render_template('attendance/record.html', service_schedules=service_schedules)


@attendance_bp.route('/individual', methods=['GET', 'POST'])
@login_required
def individual_attendance():
    """Record individual member attendance"""
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        attendance_date_str = request.form.get('attendance_date')
        attendance_date = datetime.strptime(attendance_date_str, '%Y-%m-%d').date() if attendance_date_str else date.today()
        service_type = request.form.get('service_type')
        member_ids = request.form.getlist('member_ids')
        
        recorded = 0
        for member_id in member_ids:
            # Check if already recorded
            existing = Attendance.query.filter_by(
                member_id=member_id,
                attendance_date=attendance_date,
                service_type=service_type
            ).first()
            
            if not existing:
                attendance = Attendance(
                    member_id=member_id,
                    church_id=church_id,
                    attendance_date=attendance_date,
                    service_type=service_type,
                    check_in_time=datetime.now().time(),
                    recorded_by=current_user.id
                )
                db.session.add(attendance)
                recorded += 1
        
        db.session.commit()
        
        # Update summary
        update_attendance_summary(church_id, attendance_date, service_type)
        
        flash(f'Recorded attendance for {recorded} members.', 'success')
        return redirect(url_for('attendance.individual_attendance'))
    
    # Get members and service schedules
    members = Member.query.filter_by(church_id=church_id, is_active=True).order_by(Member.first_name).all()
    service_schedules = ServiceSchedule.query.filter_by(church_id=church_id, is_active=True).all()
    
    return render_template('attendance/individual.html', 
        members=members,
        service_schedules=service_schedules
    )


@attendance_bp.route('/mark/<int:member_id>', methods=['POST'])
@login_required
def mark_attendance(member_id):
    """Quick mark attendance for a member"""
    church_id = get_current_church_id()
    member = Member.query.get_or_404(member_id)
    
    attendance_date = date.today()
    service_type = request.form.get('service_type', 'Sunday Service')
    
    # Check if already recorded
    existing = Attendance.query.filter_by(
        member_id=member_id,
        attendance_date=attendance_date,
        service_type=service_type
    ).first()
    
    if existing:
        return jsonify({'status': 'exists', 'message': 'Already marked'})
    
    attendance = Attendance(
        member_id=member_id,
        church_id=church_id,
        attendance_date=attendance_date,
        service_type=service_type,
        check_in_time=datetime.now().time(),
        recorded_by=current_user.id
    )
    db.session.add(attendance)
    db.session.commit()
    
    # Update summary
    update_attendance_summary(church_id, attendance_date, service_type)
    
    return jsonify({'status': 'success', 'message': f'{member.full_name} marked present'})


def update_attendance_summary(church_id, attendance_date, service_type):
    """Update attendance summary based on individual records"""
    # Count attendance by category
    attendances = Attendance.query.filter_by(
        church_id=church_id,
        attendance_date=attendance_date,
        service_type=service_type
    ).all()
    
    males = 0
    females = 0
    children = 0
    
    for att in attendances:
        member = Member.query.get(att.member_id)
        if member:
            if member.category == 'Child':
                children += 1
            elif member.gender == 'Male':
                males += 1
            else:
                females += 1
    
    # Update or create summary
    summary = AttendanceSummary.query.filter_by(
        church_id=church_id,
        attendance_date=attendance_date,
        service_type=service_type
    ).first()
    
    if not summary:
        summary = AttendanceSummary(
            church_id=church_id,
            attendance_date=attendance_date,
            service_type=service_type
        )
        db.session.add(summary)
    
    summary.total_males = males
    summary.total_females = females
    summary.total_children = children
    summary.total_adults = males + females
    summary.total_attendance = males + females + children
    
    db.session.commit()


@attendance_bp.route('/view/<int:id>')
@login_required
def view_attendance(id):
    """View attendance details for a specific date/service"""
    summary = AttendanceSummary.query.get_or_404(id)
    
    # Get individual attendance records
    attendances = Attendance.query.filter_by(
        church_id=summary.church_id,
        attendance_date=summary.attendance_date,
        service_type=summary.service_type
    ).all()
    
    return render_template('attendance/view.html', 
        summary=summary,
        attendances=attendances
    )


@attendance_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_attendance(id):
    """Edit attendance summary"""
    summary = AttendanceSummary.query.get_or_404(id)
    
    if request.method == 'POST':
        summary.total_males = int(request.form.get('total_males', 0))
        summary.total_females = int(request.form.get('total_females', 0))
        summary.total_children = int(request.form.get('total_children', 0))
        summary.total_adults = summary.total_males + summary.total_females
        summary.total_attendance = summary.total_adults + summary.total_children
        summary.first_timers = int(request.form.get('first_timers', 0))
        summary.notes = request.form.get('notes')
        
        db.session.commit()
        
        flash('Attendance updated successfully!', 'success')
        return redirect(url_for('attendance.list_attendance'))
    
    return render_template('attendance/edit.html', summary=summary)


@attendance_bp.route('/delete/<int:id>')
@login_required
def delete_attendance(id):
    """Delete attendance record"""
    summary = AttendanceSummary.query.get_or_404(id)
    
    # Also delete individual records
    Attendance.query.filter_by(
        church_id=summary.church_id,
        attendance_date=summary.attendance_date,
        service_type=summary.service_type
    ).delete()
    
    db.session.delete(summary)
    db.session.commit()
    
    flash('Attendance record deleted.', 'success')
    return redirect(url_for('attendance.list_attendance'))


@attendance_bp.route('/report')
@login_required
def attendance_report():
    """Attendance report with statistics"""
    church_id = get_current_church_id()
    
    # Get date range
    period = request.args.get('period', 'month')
    today = date.today()
    
    if period == 'week':
        start_date = today - timedelta(days=7)
    elif period == 'month':
        start_date = today - timedelta(days=30)
    elif period == 'quarter':
        start_date = today - timedelta(days=90)
    else:  # year
        start_date = today - timedelta(days=365)
    
    # Get summaries
    summaries = AttendanceSummary.query.filter(
        AttendanceSummary.church_id == church_id,
        AttendanceSummary.attendance_date >= start_date
    ).order_by(AttendanceSummary.attendance_date).all()
    
    # Calculate statistics
    total_services = len(summaries)
    avg_attendance = sum(s.total_attendance for s in summaries) / total_services if total_services > 0 else 0
    max_attendance = max((s.total_attendance for s in summaries), default=0)
    min_attendance = min((s.total_attendance for s in summaries), default=0)
    total_first_timers = sum(s.first_timers or 0 for s in summaries)
    
    # Attendance by service type
    by_service = db.session.query(
        AttendanceSummary.service_type,
        func.avg(AttendanceSummary.total_attendance).label('avg'),
        func.sum(AttendanceSummary.total_attendance).label('total'),
        func.count(AttendanceSummary.id).label('count')
    ).filter(
        AttendanceSummary.church_id == church_id,
        AttendanceSummary.attendance_date >= start_date
    ).group_by(AttendanceSummary.service_type).all()
    
    return render_template('attendance/report.html',
        summaries=summaries,
        total_services=total_services,
        avg_attendance=avg_attendance,
        max_attendance=max_attendance,
        min_attendance=min_attendance,
        total_first_timers=total_first_timers,
        by_service=by_service,
        period=period,
        start_date=start_date
    )


@attendance_bp.route('/member/<int:member_id>')
@login_required
def member_attendance(member_id):
    """View attendance history for a specific member"""
    member = Member.query.get_or_404(member_id)
    
    # Get attendance records
    attendances = Attendance.query.filter_by(
        member_id=member_id
    ).order_by(Attendance.attendance_date.desc()).all()
    
    # Calculate statistics
    total_attended = len(attendances)
    
    # Get attendance by month
    by_month = db.session.query(
        func.strftime('%Y-%m', Attendance.attendance_date).label('month'),
        func.count(Attendance.id).label('count')
    ).filter(
        Attendance.member_id == member_id
    ).group_by('month').order_by('month').all()
    
    return render_template('attendance/member.html',
        member=member,
        attendances=attendances,
        total_attended=total_attended,
        by_month=by_month
    )


@attendance_bp.route('/export')
@login_required
def export_report():
    """Export attendance report as CSV"""
    import csv
    from flask import make_response
    
    church_id = get_current_church_id()
    
    # Get date range
    period = request.args.get('period', 'month')
    today = date.today()
    
    if period == 'week':
        start_date = today - timedelta(days=7)
    elif period == 'month':
        start_date = today - timedelta(days=30)
    elif period == 'quarter':
        start_date = today - timedelta(days=90)
    else:  # year
        start_date = today - timedelta(days=365)
    
    # Get summaries
    summaries = AttendanceSummary.query.filter(
        AttendanceSummary.church_id == church_id,
        AttendanceSummary.attendance_date >= start_date
    ).order_by(AttendanceSummary.attendance_date).all()
    
    # Create CSV response
    response = make_response()
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=attendance_report_{today}.csv'
    
    writer = csv.writer(response)
    writer.writerow(['Date', 'Service Type', 'Males', 'Females', 'Children', 'Total', 'First Timers', 'Notes'])
    
    for s in summaries:
        writer.writerow([
            s.attendance_date.strftime('%Y-%m-%d') if s.attendance_date else '',
            s.service_type or '',
            s.total_males or 0,
            s.total_females or 0,
            s.total_children or 0,
            s.total_attendance or 0,
            s.first_timers or 0,
            s.notes or ''
        ])
    
    return response
