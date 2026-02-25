# Church Bulk SMS System

A comprehensive church management system with bulk SMS capabilities built with Python Flask.

## Features

### 1. Member Management
- Add, edit, and manage church members
- Track member details (name, phone, email, date of birth, gender, category)
- Import/Export members via CSV
- Member categories: Adult, Youth, Child
- Gender tracking: Male, Female

### 2. Birthday Messages
- **Automatic birthday detection** - System identifies members with birthdays
- **Personalized messages** - Birthday person receives a special message
- **Notification to others** - Other members can be notified about the birthday
- **Scheduled sending** - Configure automatic birthday message sending time

### 3. Event Management
- Create and manage church events/programs
- **Countdown notifications** - Send countdown messages (e.g., 7 days, 3 days, 1 day before)
- **Event start notifications** - Automatic SMS when event begins
- **Reminder system** - Configurable reminder days before events
- Event calendar view

### 4. Attendance Tracking
- Record attendance by service type
- Track Males, Females, and Children separately
- First-timers tracking
- Attendance reports and statistics
- Individual member attendance history

### 5. Financial Management
- **Income tracking**: Offerings, Tithes, Seeds, Project Offerings
- **Expense tracking**: Utilities, Rent, Salaries, etc.
- Financial reports and summaries
- Charts showing income vs expenses
- Member contribution history

### 6. Service Schedules
- Configure regular service times:
  - Tuesday Evening: 7:00 PM
  - Friday Evening: 7:00 PM
  - Sunday Service: 7:00 AM - 10:00 AM
- Automatic service reminders

### 7. Multi-Church Support
- Manage multiple church branches
- Headquarters and branch church hierarchy
- Switch between churches (for super admin)
- Church-specific data isolation

### 8. SMS Features
- Bulk SMS to all members
- Group SMS (by gender, category, department)
- Individual SMS
- Message templates
- SMS history and logs
- Multiple SMS provider support:
  - Africa's Talking
  - Twilio
  - Hubtel

### 9. Reports & Charts
- Attendance trends
- Church growth visualization
- Financial summaries
- Income vs Expense charts

## Installation

### Prerequisites
- Python 3.8+
- pip (Python package manager)

### Setup

1. **Clone or navigate to the project directory**
```bash
cd church_sms
```

2. **Create a virtual environment**
```bash
python -m venv venv
```

3. **Activate the virtual environment**
- Windows:
```bash
venv\Scripts\activate
```
- Linux/Mac:
```bash
source venv/bin/activate
```

4. **Install dependencies**
```bash
pip install -r requirements.txt
```

5. **Initialize the database**
```bash
flask init-db
```

6. **Run the application**
```bash
python run.py
```

7. **Access the application**
Open your browser and go to: `http://localhost:5000`

## First Time Setup

1. When you first access the application, you'll be prompted to register a super admin account
2. After registration, you'll set up your church information
3. Default service schedules will be created automatically:
   - Tuesday Evening Service (7:00 PM)
   - Friday Evening Service (7:00 PM)
   - Sunday Service (7:00 AM - 10:00 AM)

## SMS Provider Configuration

### Africa's Talking
1. Create an account at [africastalking.com](https://africastalking.com)
2. Get your API key and username
3. Configure in SMS Settings

### Twilio
1. Create an account at [twilio.com](https://twilio.com)
2. Get your Account SID and Auth Token
3. Configure in SMS Settings

### Hubtel (Ghana)
1. Create an account at [hubtel.com](https://hubtel.com)
2. Get your Client ID and Client Secret
3. Configure in SMS Settings

## Environment Variables (Optional)

Create a `.env` file in the project root:

```env
SECRET_KEY=your-secret-key
SMS_API_KEY=your-sms-api-key
SMS_API_USERNAME=your-username
SMS_SENDER_ID=CHURCH
```

## Project Structure

```
church_sms/
├── app/
│   ├── __init__.py          # App factory
│   ├── models.py            # Database models
│   ├── sms_utils.py         # SMS provider utilities
│   ├── tasks.py             # Scheduled tasks
│   ├── routes/
│   │   ├── auth.py          # Authentication routes
│   │   ├── main.py          # Main/dashboard routes
│   │   ├── members.py       # Member management
│   │   ├── events.py        # Event management
│   │   ├── attendance.py    # Attendance tracking
│   │   ├── sms.py           # SMS management
│   │   ├── birthday.py      # Birthday management
│   │   └── finance.py       # Financial management
│   └── templates/           # HTML templates
├── config.py                # Configuration
├── run.py                   # Application entry point
├── requirements.txt         # Python dependencies
└── README.md               # This file
```

## User Roles

- **Super Admin**: Full access to all churches and features
- **Admin**: Full access to assigned church
- **Pastor**: Access to most features
- **Secretary**: Limited access for data entry

## Scheduled Tasks

The system automatically runs these tasks:
- **Daily at 8:00 AM**: Check and send birthday messages
- **Every hour**: Check event countdowns
- **Every 15 minutes**: Check for events starting
- **Daily at 7:00 AM**: Send event reminders

## Support

For issues or feature requests, please contact the development team.

## License

This project is proprietary software for church use.
