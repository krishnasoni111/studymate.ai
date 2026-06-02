from flask import Flask, render_template, request, redirect, url_for
from dotenv import load_dotenv
import os

# Load environment variables
load_dotenv()

from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from openai import OpenAI
import PyPDF2
from gtts import gTTS

# ---------- APP SETUP ----------
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "fallback-secret")

# ---------- DATABASE ----------
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///studymate.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)
with app.app_context():
    db.create_all()

# ---------- LOGIN ----------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# ---------- OPENAI CLIENT ----------
from openai import OpenAI
import os

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
print("OPENAI KEY FOUND:", bool(os.getenv("OPENAI_API_KEY")))

# ---------- MODELS ----------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(200))

class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer)
    role = db.Column(db.String(10))
    message = db.Column(db.Text)
    title = db.Column(db.String(200))

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# ---------- TEXT TO SPEECH ----------
def generate_voice(text):
    try:
        tts = gTTS(text=text, lang='en', slow=False)
        tts.save("static/output.mp3")
    except:
        pass  # ignore voice errors if any

# ---------- HOME ----------
@app.route("/", methods=["GET", "POST"])
@login_required
def home():
    if request.method == "POST":
        question = request.form.get("question")

        if question:
            title = question[:30]

            # Save user message
            db.session.add(Chat(
                user_id=current_user.id,
                role="user",
                message=question,
                title=title
            ))
            db.session.commit()

            # Get chat history
            history = Chat.query.filter_by(user_id=current_user.id).all()

            messages = [{"role": "system", "content": "You are a helpful AI assistant."}]
            for msg in history:
                messages.append({"role": msg.role, "content": msg.message})

            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=messages
                )
                answer = response.choices[0].message.content

                # Generate voice
                generate_voice(answer)

            except Exception as e:
                answer = f"❌ AI Error: {str(e)}"

            # Save AI response
            db.session.add(Chat(
                user_id=current_user.id,
                role="assistant",
                message=answer
            ))
            db.session.commit()

    chats = Chat.query.filter_by(user_id=current_user.id).order_by(Chat.id.asc()).all()
    return render_template("index.html", chats=chats)

# ---------- PDF UPLOAD ----------
@app.route("/upload", methods=["POST"])
@login_required
def upload():
    file = request.files.get("pdf")

    if file:
        text = ""
        reader = PyPDF2.PdfReader(file)

        for page in reader.pages:
            content = page.extract_text()
            if content:
                text += content

        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "user",
                        "content": f"Summarize this PDF:\n{text[:2000]}"
                    }
                ]
            )

            answer = response.choices[0].message.content

            generate_voice(answer)

        except Exception as e:
            answer = f"❌ PDF Error: {str(e)}"

        db.session.add(Chat(
            user_id=current_user.id,
            role="assistant",
            message=answer
        ))
        db.session.commit()

    return redirect(url_for("home"))

# ---------- REGISTER ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    error = None

    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if User.query.filter_by(username=username).first():
            error = "Username already exists ❌"
        else:
            hashed_password = generate_password_hash(password)

            user = User(username=username, password=hashed_password)
            db.session.add(user)
            db.session.commit()

            return redirect(url_for("login"))

    return render_template("register.html", error=error)

# ---------- LOGIN ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    error = None

    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for("home"))
        else:
            error = "Invalid username or password ❌"

    return render_template("login.html", error=error)

# ---------- LOGOUT ----------
@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

# ---------- RUN ----------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()

    app.run(debug=True, host="0.0.0.0", port=5000)
    