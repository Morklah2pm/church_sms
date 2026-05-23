"""
Migration script to add Stripe columns to the churches table
Run this script to update the database with Stripe integration fields
"""
import sys
import os

# Add the parent directory to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db

def migrate():
    app = create_app('development')
    
    with app.app_context():
        # Import the Church model
        from app.models import Church
        
        # Check if columns exist, if not add them
        inspector = db.inspect(db.engine)
        columns = [col['name'] for col in inspector.get_columns('churches')]
        
        new_columns = ['stripe_customer_id', 'stripe_subscription_id', 'stripe_payment_intent_id']
        
        for col_name in new_columns:
            if col_name not in columns:
                print(f"Adding column: {col_name}")
                # For SQLite, we need to recreate the table
                # For production with PostgreSQL/MySQL, use Alembic
                try:
                    db.session.execute(db.text(f'ALTER TABLE churches ADD COLUMN {col_name} VARCHAR(100)'))
                    print(f"Successfully added {col_name}")
                except Exception as e:
                    print(f"Note: {e}")
                    print(f"Column {col_name} may already exist or table needs recreation")
        
        db.session.commit()
        print("Migration completed!")

if __name__ == '__main__':
    migrate()
