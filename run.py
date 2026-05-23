#!/usr/bin/env python
"""
Church Bulk SMS System
Run this file to start the application
"""

from dotenv import load_dotenv
import os

# Load .env file - check multiple possible locations
env_paths = [
    os.path.join(os.path.dirname(__file__), '.env'),  # Same folder as run.py
    os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'),  # Parent folder
]

for env_path in env_paths:
    if os.path.exists(env_path):
        load_dotenv(env_path)
        print(f"[DEBUG] Loaded .env from: {env_path}")
        break

# Debug: Print loaded API key (remove in production)
velstack_key = os.environ.get('VELSTACK_API_KEY', '')
if velstack_key:
    print(f"[DEBUG] VELSTACK_API_KEY loaded: {velstack_key[:10]}...")
else:
    print("[DEBUG] WARNING: VELSTACK_API_KEY NOT FOUND!")

from app import create_app, db
from app.models import User, Church, init_default_categories

app = create_app()


@app.shell_context_processor
def make_shell_context():
    """Make database models available in flask shell"""
    return {
        'db': db,
        'User': User,
        'Church': Church
    }


@app.cli.command('init-db')
def init_db():
    """Initialize the database with default data"""
    db.create_all()
    init_default_categories()
    print('Database initialized with default categories.')


@app.cli.command('create-admin')
def create_admin():
    """Create a super admin user"""
    import getpass
    
    username = input('Username: ')
    email = input('Email: ')
    password = getpass.getpass('Password: ')
    full_name = input('Full Name: ')
    
    if User.query.filter_by(username=username).first():
        print('Error: Username already exists.')
        return
    
    if User.query.filter_by(email=email).first():
        print('Error: Email already exists.')
        return
    
    user = User(
        username=username,
        email=email,
        full_name=full_name,
        role='super_admin',
        can_access_all_churches=True
    )
    user.set_password(password)
    
    db.session.add(user)
    db.session.commit()
    
    print(f'Super admin {username} created successfully!')


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
