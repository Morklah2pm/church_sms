"""
Stripe Payment Integration for Church SMS
Handles subscription payments using Stripe Checkout
"""
import stripe
from flask import current_app, url_for
from datetime import datetime, date, timedelta
from app.models import db, Church, Subscription

# Initialize Stripe with API key
def init_stripe(app):
    """Initialize Stripe with the API key from config"""
    stripe.api_key = app.config.get('STRIPE_SECRET_KEY')


def get_stripe_publishable_key():
    """Get the Stripe publishable key for the frontend"""
    from flask import current_app
    return current_app.config.get('STRIPE_PUBLISHABLE_KEY', '')


def create_stripe_checkout_session(church, plan):
    """
    Create a Stripe Checkout session for subscription payment
    
    Args:
        church: Church object
        plan: Plan name (free, basic, premium)
    
    Returns:
        Stripe Checkout session URL
    """
    # Get plan details
    plan_info = Subscription.PLANS.get(plan, {})
    price = plan_info.get('price', 0)
    
    # Free plan doesn't need payment
    if price == 0:
        return None
    
    # Create Stripe checkout session
    try:
        # Price in cents (multiply by 100)
        price_in_cents = int(price * 100)
        
        # Create product name
        product_name = f"Church SMS - {plan_info.get('name', plan.title())} Plan"
        
        # Get the base URL for success/cancel URLs
        base_url = current_app.config.get('BASE_URL', '')
        
        # Create checkout session
        session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[
                {
                    'price_data': {
                        'currency': 'ghs',  # Ghana Cedis
                        'product_data': {
                            'name': product_name,
                            'description': f"{plan_info.get('sms', 0)} SMS per month",
                        },
                        'unit_amount': price_in_cents,
                        'recurring': {
                            'interval': 'month',
                        },
                    },
                    'quantity': 1,
                },
            ],
            mode='subscription',
            success_url=f"{base_url}/subscription/success?session_id={{CHECKOUT_SESSION_ID}}&plan={plan}",
            cancel_url=f"{base_url}/subscription?canceled=true",
            metadata={
                'church_id': church.id,
                'church_name': church.name,
                'plan': plan,
            },
        )
        
        return session.url
    
    except stripe.error.StripeError as e:
        print(f"Stripe error: {e}")
        return None


def create_stripe_checkout_session_one_time(church, plan):
    """
    Create a Stripe Checkout session for one-time payment
    
    Args:
        church: Church object
        plan: Plan name (free, basic, premium)
    
    Returns:
        Stripe Checkout session URL
    """
    # Get plan details
    plan_info = Subscription.PLANS.get(plan, {})
    price = plan_info.get('price', 0)
    
    # Free plan doesn't need payment
    if price == 0:
        return None
    
    # Create Stripe checkout session
    try:
        # Price in cents (multiply by 100)
        price_in_cents = int(price * 100)
        
        # Create product name
        product_name = f"Church SMS - {plan_info.get('name', plan.title())} Plan"
        
        # Get the base URL for success/cancel URLs
        base_url = current_app.config.get('BASE_URL', '')
        
        # Create checkout session for one-time payment
        session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[
                {
                    'price_data': {
                        'currency': 'ghs',  # Ghana Cedis
                        'product_data': {
                            'name': product_name,
                            'description': f"Monthly subscription - {plan_info.get('sms', 0)} SMS per month",
                        },
                        'unit_amount': price_in_cents,
                    },
                    'quantity': 1,
                },
            ],
            mode='payment',
            success_url=f"{base_url}/subscription/success?session_id={{CHECKOUT_SESSION_ID}}&plan={plan}",
            cancel_url=f"{base_url}/subscription?canceled=true",
            metadata={
                'church_id': church.id,
                'church_name': church.name,
                'plan': plan,
            },
        )
        
        return session.url
    
    except stripe.error.StripeError as e:
        print(f"Stripe error: {e}")
        return None


def verify_checkout_session(session_id):
    """
    Verify a Stripe checkout session and return its details
    
    Args:
        session_id: Stripe checkout session ID
    
    Returns:
        Session object if valid, None otherwise
    """
    try:
        session = stripe.checkout.Session.retrieve(session_id)
        return session
    except stripe.error.StripeError as e:
        print(f"Stripe error: {e}")
        return None


def handle_successful_payment(session):
    """
    Handle successful payment from Stripe webhook or session verification
    
    Args:
        session: Stripe checkout session object
    
    Returns:
        True if handled successfully, False otherwise
    """
    try:
        # Get metadata
        church_id = session.get('metadata', {}).get('church_id')
        plan = session.get('metadata', {}).get('plan')
        
        if not church_id or not plan:
            print("Missing metadata in session")
            return False
        
        # Get church
        church = Church.query.get(church_id)
        if not church:
            print(f"Church not found: {church_id}")
            return False
        
        # Get plan info
        plan_info = Subscription.PLANS.get(plan, {})
        sms_included = plan_info.get('sms', 100)
        amount = plan_info.get('price', 0)
        
        # Calculate subscription dates
        start_date = date.today()
        if start_date.month == 12:
            end_date = start_date.replace(year=start_date.year + 1, month=1)
        else:
            end_date = start_date.replace(month=start_date.month + 1)
        
        # Get payment intent/subscription info
        payment_intent = session.get('payment_intent')
        stripe_subscription_id = session.get('subscription')
        
        # Create subscription record
        sub = Subscription(
            church_id=church_id,
            plan=plan,
            amount=amount,
            currency='GHS',
            payment_method='card',
            reference=payment_intent if payment_intent else stripe_subscription_id,
            status='completed',
            start_date=start_date,
            end_date=end_date,
            sms_included=sms_included,
            notes=f"Stripe Payment ID: {payment_intent or stripe_subscription_id}"
        )
        db.session.add(sub)
        
        # Update church subscription
        church.subscription_plan = plan
        church.subscription_status = 'active'
        church.subscription_start = start_date
        church.subscription_end = end_date
        church.monthly_sms_limit = sms_included
        church.subscription_amount = amount
        church.sms_used_this_month = 0
        
        # Store Stripe IDs
        if payment_intent:
            church.stripe_customer_id = session.get('customer')
            church.stripe_payment_intent_id = payment_intent
        if stripe_subscription_id:
            church.stripe_subscription_id = stripe_subscription_id
        
        db.session.commit()
        
        return True
    
    except Exception as e:
        print(f"Error handling payment: {e}")
        db.session.rollback()
        return False


def handle_subscription_cancelled(subscription_id):
    """
    Handle subscription cancellation from Stripe webhook
    
    Args:
        subscription_id: Stripe subscription ID
    """
    try:
        # Find church with this subscription
        church = Church.query.filter_by(stripe_subscription_id=subscription_id).first()
        if church:
            church.subscription_status = 'cancelled'
            church.subscription_plan = 'free'
            church.subscription_status = 'expired'
            db.session.commit()
    except Exception as e:
        print(f"Error handling cancellation: {e}")
        db.session.rollback()


def handle_subscription_updated(subscription):
    """
    Handle subscription update from Stripe webhook
    
    Args:
        subscription: Stripe subscription object
    """
    try:
        subscription_id = subscription.get('id')
        status = subscription.get('status')
        
        church = Church.query.filter_by(stripe_subscription_id=subscription_id).first()
        if church:
            if status == 'active':
                church.subscription_status = 'active'
            elif status == 'past_due':
                church.subscription_status = 'past_due'
            elif status == 'canceled':
                church.subscription_status = 'expired'
            db.session.commit()
    except Exception as e:
        print(f"Error handling subscription update: {e}")
        db.session.rollback()
