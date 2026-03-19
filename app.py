import os
from flask import Flask, render_template, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from datetime import datetime, date, timedelta

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///lifeos.db'
db = SQLAlchemy(app)

# --- Database Models ---
# Defines the structure for storing all user-logged data.

class Productivity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task = db.Column(db.String(200), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)

class Habit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    completed = db.Column(db.Boolean, default=False)
    date = db.Column(db.Date, nullable=False, default=date.today)

class Health(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    metric = db.Column(db.String(100), nullable=False)
    value = db.Column(db.String(100), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)

class Learning(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    topic = db.Column(db.String(200), nullable=False)
    time_spent = db.Column(db.Integer, nullable=False) # in minutes
    date = db.Column(db.Date, nullable=False, default=date.today)

# A dictionary to map category strings to their corresponding model classes
# This makes the delete endpoint cleaner and more scalable
MODEL_MAP = {
    'productivity': Productivity,
    'habits': Habit,
    'health': Health,
    'learning': Learning,
}

# --- API Routes ---

@app.route('/')
def index():
    """Serves the main HTML dashboard."""
    return render_template('index.html')

@app.route('/add_data', methods=['POST'])
def add_data():
    """Receives data from the frontend modals and saves it to the database."""
    try:
        data = request.get_json()
        category = data.get('category')

        if category == 'productivity':
            new_entry = Productivity(task=data.get('task', ''), duration=int(data.get('duration') or 0))
        elif category == 'habits':
            new_entry = Habit(name=data.get('name', ''), completed=bool(data.get('completed', False)))
        elif category == 'health':
            new_entry = Health(metric=data.get('metric', ''), value=data.get('value', ''))
        elif category == 'learning':
            new_entry = Learning(topic=data.get('topic', ''), time_spent=int(data.get('time_spent') or 0))
        else:
            return jsonify({'status': 'error', 'message': 'Invalid category'}), 400

        db.session.add(new_entry)
        db.session.commit()
        return jsonify({'status': 'success'})
    except Exception as e:
        db.session.rollback()
        print(f"Error saving to database: {str(e)}") # Prints error to your terminal
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/get_data')
def get_data():
    """Fetches all data and computes analytics for the dashboard visualization."""
    productivity_data = [{'duration': p.duration} for p in Productivity.query.all()]
    habits_data = [{'completed': h.completed} for h in Habit.query.all()]
    health_data = Health.query.all()
    learning_data = [{'time_spent': l.time_spent} for l in Learning.query.all()]

    # Gamification Engine Logic
    prod_xp = sum(p['duration'] for p in productivity_data) * 1
    habit_xp = sum(50 for h in habits_data if h['completed'])
    learning_xp = sum(l['time_spent'] for l in learning_data) * 2
    health_xp = len(health_data) * 10

    total_xp = prod_xp + habit_xp + learning_xp + health_xp
    xp_per_level = 500
    current_level = (total_xp // xp_per_level) + 1
    current_level_xp = total_xp % xp_per_level

    # Time-Series Trends (Last 7 Days)
    today = date.today()
    last_7_days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    trend_labels = [d.strftime('%a') for d in last_7_days]

    prod_trends = [
        db.session.query(db.func.sum(Productivity.duration)).filter(Productivity.date == d).scalar() or 0
        for d in last_7_days
    ]

    completed_habits = len([h for h in habits_data if h['completed']])
    failed_habits = len(habits_data) - completed_habits

    return jsonify({
        'productivity': productivity_data,
        'habits': habits_data,
        'health': [{'id': h.id} for h in health_data], # Pass minimal data
        'learning': learning_data,
        'gamification': {
            'total_xp': total_xp,
            'level': current_level,
            'current_level_xp': current_level_xp,
            'xp_to_next': xp_per_level - current_level_xp,
            'progress_percent': (current_level_xp / xp_per_level) * 100
        },
        'trends': {
            'labels': trend_labels,
            'productivity': prod_trends
        },
        'habit_stats': {
            'completed': completed_habits,
            'failed': failed_habits
        }
    })

# --- Individual Dashboard APIs ---

@app.route('/api/productivity')
def api_productivity():
    data = Productivity.query.order_by(Productivity.date.desc()).all()
    return jsonify([{'id': p.id, 'task': p.task, 'duration': p.duration, 'date': p.date.strftime('%Y-%m-%d')} for p in data])

@app.route('/api/habits')
def api_habits():
    data = Habit.query.order_by(Habit.date.desc()).all()
    return jsonify([{'id': h.id, 'name': h.name, 'completed': h.completed, 'date': h.date.strftime('%Y-%m-%d')} for h in data])

@app.route('/api/health')
def api_health():
    data = Health.query.order_by(Health.date.desc()).all()
    return jsonify([{'id': h.id, 'metric': h.metric, 'value': h.value, 'date': h.date.strftime('%Y-%m-%d')} for h in data])

@app.route('/api/learning')
def api_learning():
    data = Learning.query.order_by(Learning.date.desc()).all()
    return jsonify([{'id': l.id, 'topic': l.topic, 'time_spent': l.time_spent, 'date': l.date.strftime('%Y-%m-%d')} for l in data])

@app.route('/api/delete/<category>/<int:entry_id>', methods=['DELETE'])
def delete_data(category, entry_id):
    """Deletes a specific entry from the database."""
    try:
        Model = MODEL_MAP.get(category)
        if not Model:
            return jsonify({'status': 'error', 'message': 'Invalid category'}), 400

        entry = db.session.get(Model, entry_id)
        if not entry:
            return jsonify({'status': 'error', 'message': 'Entry not found'}), 404

        db.session.delete(entry)
        db.session.commit()
        return jsonify({'status': 'success', 'message': 'Entry deleted'})
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting from database: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/run_analytics')
def run_analytics():
    """Generates contextual AI-like insights based on user data."""
    productivity_total = db.session.query(db.func.sum(Productivity.duration)).scalar() or 0
    habits_completed = Habit.query.filter_by(completed=True).count()
    total_habits = Habit.query.count()
    learning_total = db.session.query(db.func.sum(Learning.time_spent)).scalar() or 0

    if productivity_total == 0:
        productivity_insight = "You haven't logged any productivity tasks yet. Start small to build momentum!"
    elif productivity_total > 240:
        productivity_insight = f"Outstanding! You've logged {productivity_total} minutes. You are in the top tier of focus today. Make sure to take breaks."
    else:
        productivity_insight = f"Solid work. You've focused for {productivity_total} minutes. Pushing for an extra 30 minutes tomorrow can level you up faster."

    if total_habits == 0:
        habit_insight = "Your habit tracker is empty. The secret to your future is hidden in your daily routine."
    else:
        completion_rate = (habits_completed / total_habits) * 100
        habit_insight = f"You have a {completion_rate:.1f}% success rate ({habits_completed}/{total_habits}). " + ("Incredible consistency!" if completion_rate > 75 else "Keep pushing to build the chain.")

    if learning_total == 0:
        learning_insight = "No learning logged. Dedicate 15 minutes to reading or a course today to keep your brain sharp."
    elif learning_total > 120:
        learning_insight = f"{learning_total} minutes of learning! You're accumulating compounding knowledge rapidly."
    else:
        learning_insight = f"Great start! {learning_total} minutes invested in yourself today. Every minute counts."

    return jsonify({
        "productivity_summary": productivity_insight,
        "habits_summary": habit_insight,
        "learning_summary": learning_insight
    })

@app.route('/generate_report')
def generate_report():
    """Creates a multi-page PDF report of all logged data."""
    pdf_path = os.path.join('static', 'report.pdf')
    c = canvas.Canvas(pdf_path, pagesize=letter)
    width, height = letter

    def draw_header(canvas_obj):
        canvas_obj.setFont("Helvetica-Bold", 16)
        canvas_obj.drawCentredString(width / 2.0, height - 50, "LifeOS Performance Report")

    def check_y_position(y_pos, canvas_obj):
        if y_pos < 70:
            canvas_obj.showPage()
            draw_header(canvas_obj)
            return height - 80
        return y_pos

    draw_header(c)
    y_position = height - 100

    sections = {
        "Productivity": Productivity.query.order_by(Productivity.date.desc()).all(),
        "Habits": Habit.query.order_by(Habit.date.desc()).all(),
        "Learning": Learning.query.order_by(Learning.date.desc()).all(),
        "Health": Health.query.order_by(Health.date.desc()).all()
    }

    for title, entries in sections.items():
        y_position = check_y_position(y_position, c)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(100, y_position, title)
        y_position -= 25
        c.setFont("Helvetica", 10)

        if not entries:
            c.drawString(120, y_position, "No data logged for this category.")
            y_position -= 20
        else:
            for entry in entries:
                y_position = check_y_position(y_position, c)
                if title == "Productivity":
                    text = f"- {entry.date.strftime('%Y-%m-%d')}: {entry.task} ({entry.duration} mins)"
                elif title == "Habits":
                    status = "Completed" if entry.completed else "Not Completed"
                    text = f"- {entry.date.strftime('%Y-%m-%d')}: {entry.name} ({status})"
                elif title == "Learning":
                    text = f"- {entry.date.strftime('%Y-%m-%d')}: {entry.topic} ({entry.time_spent} mins)"
                elif title == "Health":
                    text = f"- {entry.date.strftime('%Y-%m-%d')}: {entry.metric} - {entry.value}"
                c.drawString(120, y_position, text)
                y_position -= 15
        y_position -= 10

    c.save()
    return jsonify({'report_url': f'/static/report.pdf'})

if __name__ == '__main__':
    # This block ensures the database is created before the first request
    # and runs the app in debug mode for development.
    with app.app_context():
        db.create_all()
    app.run(debug=True)
