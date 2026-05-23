from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify, Response
from flask_login import login_required, current_user
from app import db
from app.models import Finance, FinanceCategory, FinanceSummary, Member, Event
from datetime import datetime, date, timedelta
from sqlalchemy import func, extract
import csv
import io

finance_bp = Blueprint('finance', __name__)


def get_current_church_id():
    """Get the current church ID from session or user"""
    if current_user.can_access_all_churches:
        return session.get('church_id')
    return current_user.church_id


@finance_bp.route('/')
@login_required
def finance_dashboard():
    """Finance dashboard with overview"""
    church_id = get_current_church_id()
    today = date.today()
    
    # This month's summary
    month_start = today.replace(day=1)
    
    # Get income by category
    income_by_category = db.session.query(
        FinanceCategory.name,
        func.sum(Finance.amount).label('total')
    ).join(Finance).filter(
        Finance.church_id == church_id,
        Finance.transaction_type == 'income',
        Finance.transaction_date >= month_start
    ).group_by(FinanceCategory.name).all()
    
    # Get expense by category
    expense_by_category = db.session.query(
        FinanceCategory.name,
        func.sum(Finance.amount).label('total')
    ).join(Finance).filter(
        Finance.church_id == church_id,
        Finance.transaction_type == 'expense',
        Finance.transaction_date >= month_start
    ).group_by(FinanceCategory.name).all()
    
    # Calculate totals
    total_income = sum(c[1] or 0 for c in income_by_category)
    total_expenses = sum(c[1] or 0 for c in expense_by_category)
    net_balance = total_income - total_expenses
    
    # Prepare chart data as simple lists (for Jinja2 tojson filter)
    income_labels = [c[0] for c in income_by_category]
    income_values = [float(c[1] or 0) for c in income_by_category]
    expense_labels = [c[0] for c in expense_by_category]
    expense_values = [float(c[1] or 0) for c in expense_by_category]
    
    # Get specific income types
    offerings = next((c[1] for c in income_by_category if c[0] == 'Offerings'), 0) or 0
    tithes = next((c[1] for c in income_by_category if c[0] == 'Tithes'), 0) or 0
    seeds = next((c[1] for c in income_by_category if c[0] == 'Seeds'), 0) or 0
    project_offerings = next((c[1] for c in income_by_category if c[0] == 'Project Offerings'), 0) or 0
    
    # Recent transactions
    recent_transactions = Finance.query.filter_by(
        church_id=church_id
    ).order_by(Finance.transaction_date.desc(), Finance.created_at.desc()).limit(10).all()
    
    # Last month comparison
    last_month_start = (month_start - timedelta(days=1)).replace(day=1)
    last_month_end = month_start - timedelta(days=1)
    
    last_month_income = db.session.query(func.sum(Finance.amount)).filter(
        Finance.church_id == church_id,
        Finance.transaction_type == 'income',
        Finance.transaction_date >= last_month_start,
        Finance.transaction_date <= last_month_end
    ).scalar() or 0
    
    income_change = ((total_income - last_month_income) / last_month_income * 100) if last_month_income > 0 else 0
    
    return render_template('finance/dashboard.html',
        total_income=total_income,
        total_expenses=total_expenses,
        net_balance=net_balance,
        offerings=offerings,
        tithes=tithes,
        seeds=seeds,
        project_offerings=project_offerings,
        income_labels=income_labels,
        income_values=income_values,
        expense_labels=expense_labels,
        expense_values=expense_values,
        recent_transactions=recent_transactions,
        income_change=income_change,
        month_name=today.strftime('%B %Y')
    )


@finance_bp.route('/income')
@login_required
def list_income():
    """List all income transactions"""
    church_id = get_current_church_id()
    
    # Get filter parameters
    category_id = request.args.get('category')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    
    query = Finance.query.filter_by(
        church_id=church_id,
        transaction_type='income'
    )
    
    if category_id:
        query = query.filter_by(category_id=category_id)
    if date_from:
        query = query.filter(Finance.transaction_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
    if date_to:
        query = query.filter(Finance.transaction_date <= datetime.strptime(date_to, '%Y-%m-%d').date())
    
    transactions = query.order_by(Finance.transaction_date.desc()).all()
    
    # Get income categories
    categories = FinanceCategory.query.filter_by(category_type='income', is_active=True).all()
    
    # Calculate total
    total = sum(t.amount for t in transactions)
    
    return render_template('finance/income_list.html',
        transactions=transactions,
        categories=categories,
        total=total
    )


@finance_bp.route('/expenses')
@login_required
def list_expenses():
    """List all expense transactions"""
    church_id = get_current_church_id()
    
    # Get filter parameters
    category_id = request.args.get('category')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    
    query = Finance.query.filter_by(
        church_id=church_id,
        transaction_type='expense'
    )
    
    if category_id:
        query = query.filter_by(category_id=category_id)
    if date_from:
        query = query.filter(Finance.transaction_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
    if date_to:
        query = query.filter(Finance.transaction_date <= datetime.strptime(date_to, '%Y-%m-%d').date())
    
    transactions = query.order_by(Finance.transaction_date.desc()).all()
    
    # Get expense categories
    categories = FinanceCategory.query.filter_by(category_type='expense', is_active=True).all()
    
    # Calculate total
    total = sum(t.amount for t in transactions)
    
    return render_template('finance/expense_list.html',
        transactions=transactions,
        categories=categories,
        total=total
    )


@finance_bp.route('/add-income', methods=['GET', 'POST'])
@login_required
def add_income():
    """Add income transaction"""
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        transaction_date_str = request.form.get('transaction_date')
        transaction_date = datetime.strptime(transaction_date_str, '%Y-%m-%d').date() if transaction_date_str else date.today()
        
        finance = Finance(
            church_id=church_id,
            category_id=int(request.form.get('category_id')),
            member_id=int(request.form.get('member_id')) if request.form.get('member_id') else None,
            event_id=int(request.form.get('event_id')) if request.form.get('event_id') else None,
            transaction_type='income',
            amount=float(request.form.get('amount')),
            currency=request.form.get('currency', 'GHS'),
            transaction_date=transaction_date,
            description=request.form.get('description'),
            reference_number=request.form.get('reference_number'),
            payment_method=request.form.get('payment_method'),
            receipt_number=request.form.get('receipt_number'),
            notes=request.form.get('notes'),
            recorded_by=current_user.id
        )
        
        db.session.add(finance)
        db.session.commit()
        
        flash('Income recorded successfully!', 'success')
        return redirect(url_for('finance.list_income'))
    
    # Get categories, members, and events
    categories = FinanceCategory.query.filter_by(category_type='income', is_active=True).all()
    members = Member.query.filter_by(church_id=church_id, is_active=True).order_by(Member.first_name).all()
    events = Event.query.filter_by(church_id=church_id).order_by(Event.event_date.desc()).limit(20).all()
    
    return render_template('finance/add_income.html',
        categories=categories,
        members=members,
        events=events
    )


@finance_bp.route('/add-expense', methods=['GET', 'POST'])
@login_required
def add_expense():
    """Add expense transaction"""
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        transaction_date_str = request.form.get('transaction_date')
        transaction_date = datetime.strptime(transaction_date_str, '%Y-%m-%d').date() if transaction_date_str else date.today()
        
        finance = Finance(
            church_id=church_id,
            category_id=int(request.form.get('category_id')),
            event_id=int(request.form.get('event_id')) if request.form.get('event_id') else None,
            transaction_type='expense',
            amount=float(request.form.get('amount')),
            currency=request.form.get('currency', 'GHS'),
            transaction_date=transaction_date,
            description=request.form.get('description'),
            reference_number=request.form.get('reference_number'),
            payment_method=request.form.get('payment_method'),
            receipt_number=request.form.get('receipt_number'),
            notes=request.form.get('notes'),
            recorded_by=current_user.id
        )
        
        db.session.add(finance)
        db.session.commit()
        
        flash('Expense recorded successfully!', 'success')
        return redirect(url_for('finance.list_expenses'))
    
    # Get categories and events
    categories = FinanceCategory.query.filter_by(category_type='expense', is_active=True).all()
    events = Event.query.filter_by(church_id=church_id).order_by(Event.event_date.desc()).limit(20).all()
    
    return render_template('finance/add_expense.html',
        categories=categories,
        events=events
    )


@finance_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_transaction(id):
    """Edit a transaction"""
    transaction = Finance.query.get_or_404(id)
    church_id = get_current_church_id()
    
    if request.method == 'POST':
        transaction_date_str = request.form.get('transaction_date')
        transaction.transaction_date = datetime.strptime(transaction_date_str, '%Y-%m-%d').date() if transaction_date_str else transaction.transaction_date
        
        transaction.category_id = int(request.form.get('category_id'))
        transaction.member_id = int(request.form.get('member_id')) if request.form.get('member_id') else None
        transaction.event_id = int(request.form.get('event_id')) if request.form.get('event_id') else None
        transaction.amount = float(request.form.get('amount'))
        transaction.currency = request.form.get('currency', 'GHS')
        transaction.description = request.form.get('description')
        transaction.reference_number = request.form.get('reference_number')
        transaction.payment_method = request.form.get('payment_method')
        transaction.receipt_number = request.form.get('receipt_number')
        transaction.notes = request.form.get('notes')
        
        db.session.commit()
        
        flash('Transaction updated successfully!', 'success')
        
        if transaction.transaction_type == 'income':
            return redirect(url_for('finance.list_income'))
        return redirect(url_for('finance.list_expenses'))
    
    # Get categories, members, and events
    if transaction.transaction_type == 'income':
        categories = FinanceCategory.query.filter_by(category_type='income', is_active=True).all()
    else:
        categories = FinanceCategory.query.filter_by(category_type='expense', is_active=True).all()
    
    members = Member.query.filter_by(church_id=church_id, is_active=True).order_by(Member.first_name).all()
    events = Event.query.filter_by(church_id=church_id).order_by(Event.event_date.desc()).limit(20).all()
    
    return render_template('finance/edit_transaction.html',
        transaction=transaction,
        categories=categories,
        members=members,
        events=events
    )


@finance_bp.route('/delete/<int:id>')
@login_required
def delete_transaction(id):
    """Delete a transaction"""
    transaction = Finance.query.get_or_404(id)
    transaction_type = transaction.transaction_type
    
    db.session.delete(transaction)
    db.session.commit()
    
    flash('Transaction deleted.', 'success')
    
    if transaction_type == 'income':
        return redirect(url_for('finance.list_income'))
    return redirect(url_for('finance.list_expenses'))


@finance_bp.route('/categories')
@login_required
def list_categories():
    """List finance categories"""
    categories = FinanceCategory.query.all()
    return render_template('finance/categories.html', categories=categories)


@finance_bp.route('/categories/add', methods=['GET', 'POST'])
@login_required
def add_category():
    """Add finance category"""
    if request.method == 'POST':
        category = FinanceCategory(
            name=request.form.get('name'),
            category_type=request.form.get('category_type'),
            description=request.form.get('description')
        )
        
        db.session.add(category)
        db.session.commit()
        
        flash('Category added successfully!', 'success')
        return redirect(url_for('finance.list_categories'))
    
    return render_template('finance/add_category.html')


@finance_bp.route('/categories/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_category(id):
    """Edit finance category"""
    category = FinanceCategory.query.get_or_404(id)
    
    if request.method == 'POST':
        category.name = request.form.get('name')
        category.category_type = request.form.get('category_type')
        category.description = request.form.get('description')
        category.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        
        flash('Category updated successfully!', 'success')
        return redirect(url_for('finance.list_categories'))
    
    return render_template('finance/edit_category.html', category=category)


@finance_bp.route('/report')
@login_required
def finance_report():
    """Financial report"""
    church_id = get_current_church_id()
    
    # Get date range
    period = request.args.get('period', 'month')
    today = date.today()
    
    if period == 'week':
        start_date = today - timedelta(days=7)
    elif period == 'month':
        start_date = today.replace(day=1)
    elif period == 'quarter':
        quarter_start_month = ((today.month - 1) // 3) * 3 + 1
        start_date = today.replace(month=quarter_start_month, day=1)
    else:  # year
        start_date = today.replace(month=1, day=1)
    
    # Get all transactions in period
    transactions = Finance.query.filter(
        Finance.church_id == church_id,
        Finance.transaction_date >= start_date,
        Finance.transaction_date <= today
    ).all()
    
    # Calculate summaries
    income_by_category = {}
    expense_by_category = {}
    
    for t in transactions:
        category_name = t.category.name if t.category else 'Uncategorized'
        if t.transaction_type == 'income':
            income_by_category[category_name] = income_by_category.get(category_name, 0) + t.amount
        else:
            expense_by_category[category_name] = expense_by_category.get(category_name, 0) + t.amount
    
    total_income = sum(income_by_category.values())
    total_expenses = sum(expense_by_category.values())
    net_balance = total_income - total_expenses
    
    # Daily breakdown
    daily_data = db.session.query(
        Finance.transaction_date,
        Finance.transaction_type,
        func.sum(Finance.amount).label('total')
    ).filter(
        Finance.church_id == church_id,
        Finance.transaction_date >= start_date
    ).group_by(Finance.transaction_date, Finance.transaction_type).all()
    
    return render_template('finance/report.html',
        income_by_category=income_by_category,
        expense_by_category=expense_by_category,
        total_income=total_income,
        total_expenses=total_expenses,
        net_balance=net_balance,
        daily_data=daily_data,
        period=period,
        start_date=start_date,
        end_date=today
    )


@finance_bp.route('/export')
@login_required
def export_transactions():
    """Export transactions to CSV"""
    church_id = get_current_church_id()
    
    # Get date range
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    transaction_type = request.args.get('type')
    
    query = Finance.query.filter_by(church_id=church_id)
    
    if date_from:
        query = query.filter(Finance.transaction_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
    if date_to:
        query = query.filter(Finance.transaction_date <= datetime.strptime(date_to, '%Y-%m-%d').date())
    if transaction_type:
        query = query.filter_by(transaction_type=transaction_type)
    
    transactions = query.order_by(Finance.transaction_date.desc()).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        'Date', 'Type', 'Category', 'Amount', 'Currency', 'Description',
        'Payment Method', 'Reference', 'Receipt No', 'Member', 'Notes'
    ])
    
    # Data
    for t in transactions:
        writer.writerow([
            t.transaction_date.strftime('%Y-%m-%d'),
            t.transaction_type.title(),
            t.category.name if t.category else '',
            t.amount,
            t.currency,
            t.description or '',
            t.payment_method or '',
            t.reference_number or '',
            t.receipt_number or '',
            t.member.full_name if t.member else '',
            t.notes or ''
        ])
    
    output.seek(0)
    
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment;filename=finance_report_{date.today()}.csv'}
    )


@finance_bp.route('/member/<int:member_id>')
@login_required
def member_contributions(member_id):
    """View member's contribution history"""
    member = Member.query.get_or_404(member_id)
    
    contributions = Finance.query.filter_by(
        member_id=member_id,
        transaction_type='income'
    ).order_by(Finance.transaction_date.desc()).all()
    
    # Calculate totals by category
    by_category = db.session.query(
        FinanceCategory.name,
        func.sum(Finance.amount).label('total')
    ).join(Finance).filter(
        Finance.member_id == member_id
    ).group_by(FinanceCategory.name).all()
    
    total_contributions = sum(c.amount for c in contributions)
    
    return render_template('finance/member_contributions.html',
        member=member,
        contributions=contributions,
        by_category=by_category,
        total_contributions=total_contributions
    )


# API endpoints for charts
@finance_bp.route('/api/income-trend')
@login_required
def income_trend_api():
    """Get income trend data for charts"""
    church_id = get_current_church_id()
    months = request.args.get('months', 6, type=int)
    
    today = date.today()
    data = []
    
    for i in range(months - 1, -1, -1):
        month_date = today.replace(day=1) - timedelta(days=i * 30)
        month_start = month_date.replace(day=1)
        if month_date.month == 12:
            month_end = month_date.replace(year=month_date.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            month_end = month_date.replace(month=month_date.month + 1, day=1) - timedelta(days=1)
        
        income = db.session.query(func.sum(Finance.amount)).filter(
            Finance.church_id == church_id,
            Finance.transaction_type == 'income',
            Finance.transaction_date >= month_start,
            Finance.transaction_date <= month_end
        ).scalar() or 0
        
        expenses = db.session.query(func.sum(Finance.amount)).filter(
            Finance.church_id == church_id,
            Finance.transaction_type == 'expense',
            Finance.transaction_date >= month_start,
            Finance.transaction_date <= month_end
        ).scalar() or 0
        
        data.append({
            'month': month_start.strftime('%b %Y'),
            'income': float(income),
            'expenses': float(expenses),
            'net': float(income - expenses)
        })
    
    return jsonify(data)
