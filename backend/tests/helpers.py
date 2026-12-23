PASSWORD = "test-password-123"


def auth(client, email, password=PASSWORD):
    """Log in the way scripts do (token in the body via X-Auth-Mode) and return Bearer headers.
    The cookie the server also sets is discarded so one user's login never authenticates another user's request."""
    r = client.post("/auth/login", json={"email": email, "password": password}, headers={"X-Auth-Mode": "bearer"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_user(client, admin_headers, email, role, org_id="", lab_id="", password=PASSWORD):
    """Create a user through the API (as `admin_headers`) and return that user's auth headers."""
    r = client.post("/auth/create-user", headers=admin_headers,
                    json={"email": email, "password": password, "role": role, "org_id": org_id, "lab_id": lab_id})
    assert r.status_code == 200, r.text
    return auth(client, email, password)


def report_payload(side, student_index=0, **over):
    """A valid /report/generate body for one student of world.acme / world.beta."""
    body = {
        "org_id": side.org, "lab_id": side.lab, "school_id": side.school, "academic_year": "2025-26",
        "medium": "english", "subject_id": side.subject, "subject_name": "robotics foundation",
        "batch_id": side.batch, "batch_name": "Batch", "student_id": side.students[student_index],
        "student_name": f"Student {student_index}", "selected_phases": ["Phase 1"],
        "phase_results": {"Phase 1": {"questions": {"Is it Q1": {"response": "Yes", "score": 3}}}},
        "teacher_remark": "well done",
    }
    body.update(over)
    return body
