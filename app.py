import csv
import io
import os

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)
from sqlalchemy import func

from config import Config
from llm_service import build_system_prompt, call_gemini, estimate_cost
from models import Message, Session, UsageLog, db


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.from_object(Config)
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        db_path = os.path.join(app.instance_path, "prep_room.db")
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    db.init_app(app)
    with app.app_context():
        db.create_all()

    register_routes(app)
    return app


def register_routes(app):

    @app.context_processor
    def inject_active_session():
        """Makes `active_session` available in every template so the top
        nav can show a session chip without every route passing it in."""
        session_id = flask_session.get("prep_session_id")
        active = db.session.get(Session, session_id) if session_id else None
        return {"active_session": active}

    # ------------------------------------------------------------------
    # Onboarding
    # ------------------------------------------------------------------
    @app.route("/", methods=["GET"])
    def onboarding():
        return render_template("onboarding.html")

    @app.route("/", methods=["POST"])
    def start_session():
        user_name = request.form.get("user_name", "").strip() or "Candidate"
        target_role = request.form.get("target_role", "").strip()
        experience_level = request.form.get("experience_level", "").strip()
        weak_areas = request.form.getlist("weak_areas")
        target_companies = request.form.get("target_companies", "").strip()
        interview_date = request.form.get("interview_date", "").strip()

        if not target_role or not experience_level:
            return (
                render_template(
                    "onboarding.html",
                    error="Target role and experience level are required.",
                ),
                400,
            )

        onboarding_data = {
            "target_role": target_role,
            "experience_level": experience_level,
            "weak_areas": weak_areas,
            "target_companies": target_companies,
            "interview_date": interview_date,
        }

        new_session = Session(user_name=user_name, onboarding_data=onboarding_data)
        db.session.add(new_session)
        db.session.commit()

        flask_session["prep_session_id"] = new_session.id
        return redirect(url_for("chat_page"))

    # ------------------------------------------------------------------
    # Chat
    # ------------------------------------------------------------------
    @app.route("/chat", methods=["GET"])
    def chat_page():
        session_id = flask_session.get("prep_session_id")
        if not session_id:
            return redirect(url_for("onboarding"))

        current = db.session.get(Session, session_id)
        if not current:
            flask_session.pop("prep_session_id", None)
            return redirect(url_for("onboarding"))

        messages = (
            Message.query.filter_by(session_id=session_id)
            .order_by(Message.created_at.asc())
            .all()
        )
        return render_template("chat.html", session=current, messages=messages)

    @app.route("/chat", methods=["POST"])
    def chat_send():
        session_id = flask_session.get("prep_session_id")
        if not session_id:
            return jsonify({"error": "No active session. Please start onboarding again."}), 400

        current = db.session.get(Session, session_id)
        if not current:
            return jsonify({"error": "Session not found."}), 404

        payload = request.get_json(silent=True) or {}
        user_text = (payload.get("message") or "").strip()
        if not user_text:
            return jsonify({"error": "Message cannot be empty."}), 400

        # 1. Persist the user's turn immediately so it's part of history
        #    even if the API call below fails or is capped.
        user_msg = Message(session_id=session_id, role="user", content=user_text)
        db.session.add(user_msg)
        db.session.commit()

        # 2. Stretch goal: per-session cost cap. If this session has
        #    already spent its budget, skip the API call entirely rather
        #    than making a real call and logging fake numbers.
        cap = app.config.get("SESSION_COST_CAP_USD")
        if cap:
            spent = (
                db.session.query(func.coalesce(func.sum(UsageLog.estimated_cost_usd), 0.0))
                .filter_by(session_id=session_id)
                .scalar()
            )
            if spent >= cap:
                warning = (
                    f"We've reached this session's estimated cost cap "
                    f"(${cap:.2f}). Start a new session from the top nav to "
                    f"keep practicing — this session's history stays on "
                    f"your dashboard."
                )
                warn_msg = Message(session_id=session_id, role="assistant", content=warning)
                db.session.add(warn_msg)
                db.session.commit()
                return jsonify({"reply": warning, "usage": None, "cap_reached": True})

        # 3. Multi-turn: pull EVERY message for this session, not just the
        #    latest one, and send the whole thing back to Gemini.
        history_rows = (
            Message.query.filter_by(session_id=session_id)
            .order_by(Message.created_at.asc())
            .all()
        )
        history = [{"role": m.role, "content": m.content} for m in history_rows]
        system_prompt = build_system_prompt(current.onboarding_data or {}, current.user_name)

        try:
            result = call_gemini(system_prompt, history)
        except Exception as exc:
            return jsonify({"error": f"LLM call failed: {exc}"}), 502

        # 4. Persist the assistant's reply.
        assistant_msg = Message(session_id=session_id, role="assistant", content=result["text"])
        db.session.add(assistant_msg)
        db.session.commit()

        # 5. Compute cost from REAL usage_metadata and log exactly one row
        #    for this API call.
        cost = estimate_cost(result["input_tokens"], result["output_tokens"])
        usage_log = UsageLog(
            session_id=session_id,
            message_id=assistant_msg.id,
            input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"],
            total_tokens=result["total_tokens"],
            estimated_cost_usd=cost,
            model_name=app.config["GEMINI_MODEL"],
        )
        db.session.add(usage_log)
        db.session.commit()

        return jsonify({"reply": result["text"], "usage": usage_log.to_dict()})

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @app.route("/dashboard")
    def dashboard_page():
        return render_template("dashboard.html")

    @app.route("/api/usage")
    def api_usage():
        logs = UsageLog.query.order_by(UsageLog.created_at.desc()).all()
        sessions = {s.id: s for s in Session.query.all()}

        total_requests = len(logs)
        total_input = sum(l.input_tokens for l in logs)
        total_output = sum(l.output_tokens for l in logs)
        total_tokens = sum(l.total_tokens for l in logs)
        total_cost = sum(l.estimated_cost_usd for l in logs)

        per_session = {}
        for l in logs:
            sid = l.session_id
            if sid not in per_session:
                sess = sessions.get(sid)
                per_session[sid] = {
                    "session_id": sid,
                    "user_name": sess.user_name if sess else "Unknown",
                    "target_role": (sess.onboarding_data or {}).get("target_role") if sess else None,
                    "requests": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "cost_usd": 0.0,
                }
            row = per_session[sid]
            row["requests"] += 1
            row["input_tokens"] += l.input_tokens
            row["output_tokens"] += l.output_tokens
            row["total_tokens"] += l.total_tokens
            row["cost_usd"] += l.estimated_cost_usd

        recent = []
        for l in logs[:50]:
            d = l.to_dict()
            d["user_name"] = sessions[l.session_id].user_name if l.session_id in sessions else "Unknown"
            recent.append(d)

        return jsonify(
            {
                "summary": {
                    "total_requests": total_requests,
                    "total_input_tokens": total_input,
                    "total_output_tokens": total_output,
                    "total_tokens": total_tokens,
                    "total_cost_usd": round(total_cost, 6),
                    "model_name": app.config["GEMINI_MODEL"],
                },
                "per_session": sorted(
                    per_session.values(), key=lambda r: r["cost_usd"], reverse=True
                ),
                "recent_requests": recent,
            }
        )

    @app.route("/api/usage/export")
    def export_usage_csv():
        """Stretch goal: export usage as CSV from the dashboard."""
        logs = UsageLog.query.order_by(UsageLog.created_at.asc()).all()
        sessions = {s.id: s for s in Session.query.all()}

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id", "created_at", "session_id", "candidate", "model",
                "input_tokens", "output_tokens", "total_tokens", "estimated_cost_usd",
            ]
        )
        for l in logs:
            sess = sessions.get(l.session_id)
            writer.writerow(
                [
                    l.id,
                    l.created_at.isoformat(),
                    l.session_id,
                    sess.user_name if sess else "Unknown",
                    l.model_name,
                    l.input_tokens,
                    l.output_tokens,
                    l.total_tokens,
                    round(l.estimated_cost_usd, 6),
                ]
            )

        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=usage_export.csv"},
        )


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
