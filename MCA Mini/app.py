from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
from encryption import encrypt

app = Flask(__name__)
app.secret_key = "supersecretkey"  # Required for flash messages

# --- Database setup ---
def init_db():
    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()

    # Donations table (with user_id, project_id support)
    c.execute('''
    CREATE TABLE IF NOT EXISTS donations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        contributor_name TEXT NOT NULL,
        project_name TEXT NOT NULL,
        amount REAL NOT NULL,
        reward_tier TEXT NOT NULL,
        user_id INTEGER,
        project_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(project_id) REFERENCES project(id)
    )
    ''')

    # Credit cards table
    c.execute('''
    CREATE TABLE IF NOT EXISTS credit_cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        donation_id INTEGER NOT NULL,
        card_number TEXT NOT NULL,
        expiry_date TEXT NOT NULL,
        cvv TEXT NOT NULL,
        cardholder_name TEXT NOT NULL,
        FOREIGN KEY (donation_id) REFERENCES donations(id)
    );
    ''')

    # Project tiers table
    c.execute("""
        CREATE TABLE IF NOT EXISTS project_tiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            title TEXT NOT NULL,
            reward TEXT NOT NULL,
            delivery TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES project(id)
        )
    """)

    # Users table
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    )''')

    # Projects table
    c.execute('''CREATE TABLE IF NOT EXISTS project (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT,
        fundgoal REAL NOT NULL,
        durationofcampaign INTEGER NOT NULL,
        projectlocation TEXT NOT NULL
    )''')

    # ✅ Ensure 'status' column exists
    c.execute("PRAGMA table_info(project)")
    columns = [col[1] for col in c.fetchall()]
    if "status" not in columns:
        c.execute("ALTER TABLE project ADD COLUMN status TEXT DEFAULT 'Active'")
        print("✅ Added 'status' column to project table")

    # User activities table
    c.execute("""
        CREATE TABLE IF NOT EXISTS user_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            activity TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ Database ready with users, projects, donations, tiers, and activities!")

init_db()

# --- Routes ---
@app.route("/")
def index():
    return render_template("index.html")   

# Signup
@app.route("/signup", methods=["POST"])
def signup():
    name = request.form["name"]
    email = request.form["email"]
    password = request.form["password"]

    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)", 
                  (name, email, password))
        conn.commit()
    except sqlite3.IntegrityError:
        return "⚠️ Email already exists!"
    finally:
        conn.close()
    return redirect(url_for("index"))

# Login
@app.route("/login", methods=["POST"])
def login():
    email = request.form["email"]
    password = request.form["password"]

    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=? AND password=?", (email, password))
    user = c.fetchone()
    conn.close()

    if user:
        session["user_id"] = user[0]  # Save user ID
        session["user_name"] = user[1]  # Save user name

        # Log login activity
        conn = sqlite3.connect("crowd.db")
        c = conn.cursor()
        c.execute("INSERT INTO user_activities (user_id, activity) VALUES (?, ?)", 
                  (user[0], "Logged in"))
        conn.commit()
        conn.close()

        return redirect(url_for("home"))  
    else:
        return "❌ Invalid credentials. Please try again."
    
# Logout
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# Homepage
@app.route("/home")
def home():
    conn = sqlite3.connect("crowd.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""
        SELECT 
            p.id, p.title, p.category, p.description, p.fundgoal, 
            p.durationofcampaign, p.projectlocation, p.status,
            COALESCE(SUM(d.amount), 0) as total_donated
        FROM project p
        LEFT JOIN donations d ON p.id = d.project_id
        GROUP BY p.id
    """)
    projects = c.fetchall()
    conn.close()

    projects_data = []
    for p in projects:
        progress = (p["total_donated"] / p["fundgoal"] * 100) if p["fundgoal"] > 0 else 0
        projects_data.append({
            "id": p["id"],
            "title": p["title"],
            "category": p["category"],
            "description": p["description"],
            "goal": p["fundgoal"],
            "duration": p["durationofcampaign"],
            "location": p["projectlocation"],
            "donated": p["total_donated"],
            "progress": round(progress, 2),
            "status": p["status"]
        })

    return render_template("home.html", projects=projects_data)

# Live progress endpoint
@app.route("/projects-progress")
def projects_progress():
    conn = sqlite3.connect("crowd.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""
        SELECT 
            p.id, p.fundgoal,
            COALESCE(SUM(d.amount), 0) as total_donated
        FROM project p
        LEFT JOIN donations d ON p.id = d.project_id
        GROUP BY p.id
    """)
    projects = c.fetchall()
    conn.close()

    return jsonify([{"id": p["id"], "donated": p["total_donated"], "goal": p["fundgoal"]} for p in projects])

# Start Project Form
@app.route("/start-project")
def start_project():
    return render_template("start-project.html")

# Add Project
@app.route("/add_project", methods=["POST"])
def add_project():
    import json
    title = request.form["title"]
    category = request.form["category"]
    description = request.form["description"]
    fundgoal = request.form["fundgoal"]
    duration = request.form["durationofcampaign"]
    location = request.form["projectlocation"]
    tiers_json = request.form.get("tiers_json")  

    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()
    
    c.execute("""
        INSERT INTO project (title, category, description, fundgoal, durationofcampaign, projectlocation)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (title, category, description, fundgoal, duration, location))
    project_id = c.lastrowid

    if tiers_json:
        tiers = json.loads(tiers_json)
        for tier in tiers:
            c.execute("""
                INSERT INTO project_tiers (project_id, amount, title, reward, delivery)
                VALUES (?, ?, ?, ?, ?)
            """, (project_id, tier["amount"], tier["title"], tier["reward"], tier["delivery"]))

    # Log activity
    if "user_id" in session:
        c.execute("INSERT INTO user_activities (user_id, activity) VALUES (?, ?)", 
                  (session["user_id"], f"Started project: {title}"))

    conn.commit()
    conn.close()
    return redirect(url_for("home"))

# Show All Projects
@app.route("/projects")
def projects():
    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()
    c.execute("SELECT * FROM project")
    projects = c.fetchall()
    conn.close()
    return render_template("projects.html", projects=projects)

# Payment Page
@app.route("/payment")
def payment():
    project_id = request.args.get("project")
    amount = request.args.get("amount", 0)
    project_name = "Unknown Project"
    
    if project_id:
        conn = sqlite3.connect("crowd.db")
        c = conn.cursor()
        c.execute("SELECT title, fundgoal FROM project WHERE id=?", (project_id,))
        project = c.fetchone()
        conn.close()
        if project:
            project_name = project[0]
            if not amount:
                amount = project[1]

    try:
        amount = float(amount)
    except (ValueError, TypeError):
        amount = 0.0

    return render_template("payment.html", project_name=project_name, amount=amount, project_id=project_id)

# Process Payment
@app.route("/process_payment", methods=["POST"])
def process_payment():
    contributor = request.form.get("contributorName")
    project_name = request.form.get("projectName")
    amount = float(request.form.get("amount") or 0)
    reward_tier = request.form.get("rewardTier")
    project_id = request.form.get("project_id")  

    card_number = request.form.get("cardNumber")
    expiry_date = request.form.get("expiryDate")
    cvv = request.form.get("cvv")
    holder_name = request.form.get("cardholderName")

    conn = sqlite3.connect("crowd.db")
    c = conn.cursor()

    # Insert donation
    c.execute("""
        INSERT INTO donations (contributor_name, project_name, amount, reward_tier, user_id, project_id)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (contributor, project_name, amount, reward_tier, session.get("user_id"), project_id))
    donation_id = c.lastrowid

    # Save credit card securely
    c.execute("""
        INSERT INTO credit_cards (donation_id, card_number, expiry_date, cvv, cardholder_name)
        VALUES (?, ?, ?, ?, ?)
    """, (
        donation_id,
        encrypt(card_number),
        encrypt(expiry_date),
        encrypt(cvv),
        encrypt(holder_name)
    ))

    # Log funding activity
    if "user_id" in session:
        c.execute("INSERT INTO user_activities (user_id, activity) VALUES (?, ?)", 
                  (session["user_id"], f"Funded project: {project_name}"))

    # ✅ Check and update project funding status
    c.execute("""
        SELECT fundgoal, COALESCE(SUM(amount), 0) as total_donated
        FROM project p
        LEFT JOIN donations d ON p.id = d.project_id
        WHERE p.id=?
    """, (project_id,))
    project = c.fetchone()
    fundgoal = project[0] or 0
    total_donated = project[1] or 0

    if total_donated >= fundgoal and project_id:
        c.execute("UPDATE project SET status='Completed' WHERE id=?", (project_id,))

    conn.commit()
    conn.close()

    # ✅ Always redirect to homepage after donation
    return redirect(url_for("home"))

# Dashboard Routes
@app.route("/dashboard")
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template("dashboard.html")

# --- Dashboard Data ---
@app.route("/dashboard-data")
def dashboard_data():
    if 'user_id' not in session:
        return jsonify({"error": "Not logged in"}), 401

    user_id = session['user_id']

    with sqlite3.connect("crowd.db") as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # Get user's name
        c.execute("SELECT name FROM users WHERE id=?", (user_id,))
        user = c.fetchone()
        user_name = user["name"] if user else "Unknown"

        # Total invested by user
        c.execute("SELECT COALESCE(SUM(amount),0) as total FROM donations WHERE user_id=?", (user_id,))
        total_invested = c.fetchone()["total"]

        # Projects invested in (with progress)
        c.execute("""
            SELECT 
                p.title AS project_name,
                d.amount AS amount_invested,
                p.fundgoal AS goal,
                COALESCE(SUM(all_d.amount), 0) AS total_donated
            FROM donations d
            JOIN project p ON d.project_id = p.id
            LEFT JOIN donations all_d ON all_d.project_id = p.id
            WHERE d.user_id = ?
            GROUP BY p.id, d.id
        """, (user_id,))
        invested_projects = [
            {
                "project_name": row["project_name"],
                "amount": row["amount_invested"],
                "goal": row["goal"],
                "total_donated": row["total_donated"],
                "progress": round((row["total_donated"] / row["goal"]) * 100, 2) if row["goal"] > 0 else 0,
                "status": "Funded" if row["total_donated"] >= row["goal"] else "Active"
            }
            for row in c.fetchall()
        ]

        # Recent activities
        c.execute("""
            SELECT activity, created_at 
            FROM user_activities 
            WHERE user_id=? 
            ORDER BY created_at DESC 
            LIMIT 10
        """, (user_id,))
        activities = [{"activity": row["activity"], "date": row["created_at"]} for row in c.fetchall()]

    return jsonify({
        "user_name": user_name,
        "total_invested": total_invested,
        "invested_projects": invested_projects,
        "activities": activities
    })

# About Page
@app.route("/about")
def about():
    return render_template("about.html")

if __name__ == "__main__":
    app.run(debug=True)
