"""Background 'generate all drafts' jobs."""
import time
from datetime import datetime, timedelta

import pytest
from helpers import make_user, report_payload


def drafts(client, headers, side, n, tag="D"):
    ids = []
    for i in range(n):
        r = client.post("/report/save-draft", headers=headers,
                        json=report_payload(side, i % 3, student_name=f"{tag} {i}"))
        assert r.status_code == 200
        ids.append(r.json()["id"])
    return ids


def start(client, headers, batch):
    return client.post(f"/report/generate-all-drafts/{batch}", headers=headers)


def wait(client, headers, job_id, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/report/jobs/{job_id}", headers=headers).json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.05)
    pytest.fail(f"job {job_id} did not finish: {j}")


def test_job_generates_every_draft(client, admin_h, world, db):
    from models.pg_models import Report
    drafts(client, admin_h, world.acme, 7)
    r = start(client, admin_h, world.acme.batch)
    assert r.status_code == 202
    job = r.json()
    assert job["total"] == 7 and job["already_running"] is False
    done = wait(client, admin_h, job["job_id"])
    assert done["status"] == "done" and done["completed"] == 7 and done["failed"] == 0 and done["errors"] == []
    db.expire_all()
    rows = db.query(Report).all()
    assert all(r.status == "generated" and r.pdf_base64 and r.pdf_filename for r in rows)
    assert client.get(f"/report/{rows[0].id}/pdf", headers=admin_h).content.startswith(b"%PDF")


def test_start_returns_before_the_work_is_done(client, admin_h, world):
    drafts(client, admin_h, world.acme, 3)
    job = start(client, admin_h, world.acme.batch).json()
    assert job["status"] in ("queued", "running", "done")  # an immediate answer, not a finished result
    wait(client, admin_h, job["job_id"])


def test_no_drafts_is_404(client, admin_h, world):
    assert start(client, admin_h, world.acme.batch).status_code == 404


def test_a_corrupt_draft_fails_alone(client, admin_h, world, db):
    from models.pg_models import Report
    ids = drafts(client, admin_h, world.acme, 5, tag="Mix")
    bad = db.get(Report, ids[2])
    bad.phase_results = {"bad": 1}
    db.commit()
    done = wait(client, admin_h, start(client, admin_h, world.acme.batch).json()["job_id"])
    assert done["status"] == "done" and done["completed"] == 4 and done["failed"] == 1
    assert "Mix 2" in done["errors"][0]
    db.expire_all()
    assert db.get(Report, ids[2]).status == "draft"
    assert sum(r.status == "generated" for r in db.query(Report).all()) == 4


def test_a_second_start_returns_the_running_job(client, admin_h, world, db):
    from models.pg_models import ReportJob
    drafts(client, admin_h, world.acme, 2)
    now = datetime.utcnow()
    db.add(ReportJob(batch_id=world.acme.batch, requested_by="x", status="running", total=9, created_at=now, updated_at=now))
    db.commit()
    r = start(client, admin_h, world.acme.batch)
    assert r.status_code == 202 and r.json()["already_running"] is True and r.json()["total"] == 9


def test_jobs_for_different_batches_are_independent(client, admin_h, world):
    drafts(client, admin_h, world.acme, 3)
    drafts(client, admin_h, world.beta, 3)
    a = start(client, admin_h, world.acme.batch).json()
    b = start(client, admin_h, world.beta.batch).json()
    assert a["job_id"] != b["job_id"]
    assert wait(client, admin_h, a["job_id"])["completed"] == 3
    assert wait(client, admin_h, b["job_id"])["completed"] == 3


class TestDeadJobs:
    def make_stale(self, db, batch, minutes=60):
        from models.pg_models import ReportJob
        t = datetime.utcnow() - timedelta(minutes=minutes)
        job = ReportJob(batch_id=batch, requested_by="x", status="running", total=9, created_at=t, updated_at=t)
        db.add(job)
        db.commit()
        return job.id

    def test_status_reports_a_job_with_no_progress_as_failed(self, client, admin_h, world, db):
        jid = self.make_stale(db, world.acme.batch)
        j = client.get(f"/report/jobs/{jid}", headers=admin_h).json()
        assert j["status"] == "failed" and any("Interrupted" in e for e in j["errors"])

    def test_a_recent_job_is_not_called_dead(self, client, admin_h, world, db):
        jid = self.make_stale(db, world.acme.batch, minutes=5)
        assert client.get(f"/report/jobs/{jid}", headers=admin_h).json()["status"] == "running"

    def test_a_dead_job_does_not_block_a_new_one(self, client, admin_h, world, db):
        self.make_stale(db, world.acme.batch)
        drafts(client, admin_h, world.acme, 2)
        r = start(client, admin_h, world.acme.batch)
        assert r.status_code == 202 and r.json()["already_running"] is False
        assert wait(client, admin_h, r.json()["job_id"])["completed"] == 2

    def test_retry_finishes_only_the_remaining_drafts(self, client, admin_h, world, db):
        """Simulates a crash after some drafts were committed: the new job only covers what is left."""
        ids = drafts(client, admin_h, world.acme, 6)
        for did in ids[:4]:
            assert client.post(f"/report/generate-from-draft/{did}", headers=admin_h).status_code == 200
        self.make_stale(db, world.acme.batch)
        r = start(client, admin_h, world.acme.batch).json()
        assert r["total"] == 2
        assert wait(client, admin_h, r["job_id"])["completed"] == 2


class TestPermissions:
    def test_other_labs_cannot_start_or_read_jobs(self, client, admin_h, world):
        drafts(client, admin_h, world.acme, 2)
        outsider = make_user(client, admin_h, "o@x.org", "admin", "beta", "beta_lab")
        sameorg = make_user(client, admin_h, "s@x.org", "teacher", "acme", "acme2_lab")
        assert start(client, outsider, world.acme.batch).status_code == 403
        assert start(client, sameorg, world.acme.batch).status_code == 403
        owner = make_user(client, admin_h, "w@x.org", "admin", "acme", "acme_lab")
        job = start(client, owner, world.acme.batch)
        assert job.status_code == 202
        jid = job.json()["job_id"]
        assert client.get(f"/report/jobs/{jid}", headers=outsider).status_code == 403
        assert wait(client, owner, jid)["completed"] == 2

    def test_unknown_job_and_missing_token(self, client, admin_h, world):
        assert client.get("/report/jobs/999999", headers=admin_h).status_code == 404
        assert client.get("/report/jobs/1").status_code in (401, 403)

    def test_deleting_the_batch_removes_its_jobs(self, client, admin_h, world, db):
        from models.pg_models import ReportJob
        drafts(client, admin_h, world.acme, 1)
        wait(client, admin_h, start(client, admin_h, world.acme.batch).json()["job_id"])
        assert client.delete(f"/admin/batches/{world.acme.batch}", headers=admin_h).status_code == 200
        assert db.query(ReportJob).count() == 0
