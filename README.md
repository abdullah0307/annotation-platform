# Medical Annotation Platform: access and project management

This build covers the foundation the annotation tool needs before any labelling
screens exist: who the people are, what each role may do, how admins manage
users and projects, and how uploaded data is organised and checked. The
annotation canvas (boxes, masks, DICOM and NIfTI viewers) is the next phase and
will plug into the same project and permission model.

## Run it

From the `annotation_system` folder, run:

```bash
./run.sh
```

It works from any folder, creates its own Python environment on the first run,
and listens on http://127.0.0.1:8000 (this computer only). Open that address and
sign in as the administrator.

- **First start:** the administrator account is created and its temporary password
  is printed in the terminal once. Copy it from there. You are asked to choose a
  new password at first sign-in.
- **Other computers on the network:** `HOST=0.0.0.0 ./run.sh`. Only do this on a
  trusted network, because the app does not use HTTPS yet.
- **Another port:** `PORT=9000 ./run.sh`.
- **Your own admin email and password:** set `ANNOT_ADMIN_EMAIL` and
  `ANNOT_ADMIN_PASSWORD` before running. Use these only for the first start.
- **Session key:** a random key is saved in the `data` folder, so restarting the
  server keeps people signed in. To use your own key instead, set `ANNOT_SECRET_KEY`.
- **Forgot the administrator password:** run `./run.sh reset-admin`. It sets a new
  password and keeps all data. You type the new password privately, twice. Add
  `--new-email you@hospital.org` to change the administrator's email at the same time.

Run the tests:

```bash
pytest
```

## Who can do what

**System roles** (one per account)

| Role | Can do |
|---|---|
| System administrator | Create, edit, deactivate users; set profile type, licence and credential verification; create projects; view the audit log; manage every project |
| Standard user | Work only in projects they are assigned to; edit their own contact details and password |

**Profile types** (describe the person; drive what project roles they may hold)

`doctor`, `clinical_staff` (nurse, radiographer, technician), `researcher`, `student`, `other`

**Project roles** (one per person per project)

| Permission | Project manager | Clinical reviewer | Annotator | Viewer | Admin (not a member) |
|---|:-:|:-:|:-:|:-:|:-:|
| Manage members, settings, label classes | ✓ | | | | ✓ |
| Upload and delete data | ✓ | | | | ✓ |
| View data | ✓ | ✓ | ✓ | ✓ | ✓ |
| Export data | ✓ | | | | ✓ |
| Annotate | | ✓ | ✓ | | |
| Review and approve | | ✓ | | | |

**Rules enforced by the server (not just hidden in the UI)**

- Only a doctor whose credentials an administrator has verified can be a clinical reviewer.
- Users cannot change their own profile type, licence, credential status or system role.
- Non-members get "Project not found" rather than "forbidden", so project names are not revealed.
- A project always keeps at least one manager.
- An administrator cannot remove their own admin access or deactivate themselves, and the system keeps at least one active administrator.
- Deactivating a user, or resetting their password, ends their sessions immediately.
- Users created or reset by an administrator must change their password at first sign-in. Until they do, the API refuses everything except reading their own account and changing the password.
- Archived projects are read-only.
- Duplicate files (same content) are rejected within a project. Unsupported file types are rejected.
- Every sign-in, profile change, user change, membership change, upload and deletion is written to the audit log. Failed sign-ins are logged for existing accounts only.
- Staff search (for adding people to projects) is limited to administrators and project managers, and does not return email addresses or licence numbers.

## Decisions to confirm

These are sensible defaults I chose. Each is one line to change if the hospital wants otherwise.

1. **Managers do not label or approve.** Clinical sign-off always comes from a verified doctor reviewer, so the person running the project is not also the person approving the data. A doctor who leads a project should be added as a reviewer for the sign-off work.
2. **Only verified doctors can review.** Non-doctors can annotate under supervision.
3. **Administrators do not label or approve** unless they are also added to a project with that role.
4. **Only administrators create projects.** Managers run projects once they exist.
5. **One role per person per project.**
6. **Users are deactivated, never deleted,** so the audit trail stays complete.

## Layout

```
app/
  main.py          start-up, router registration, first-run admin bootstrap
  config.py        settings from ANNOT_* environment variables
  models.py        database tables
  permissions.py   the access matrix; the single source of truth for roles
  security.py      password hashing and policy, session tokens
  deps.py          who is calling, and project-level permission checks
  services.py      audit logging, safe field updates, shared checks
  schemas.py       request and response shapes
  routers/         auth, users, projects, items (uploads), audit_log, meta
static/            web interface (plain HTML, CSS and JavaScript)
tests/             access-control tests (21)
```

To change what a role can do, edit `app/permissions.py`. The tests in
`tests/test_access.py` will show any rule that changed.

## Limitations of this build

- No annotation canvas yet (Phase 1 of the plan).
- No DICOM de-identification yet (Phase 2). Uploaded DICOM headers are stored as received.
- No login rate limiting or lockout yet. Add it before exposing the server outside the hospital network.
- Run behind HTTPS (for example nginx with a certificate). Passwords and tokens travel over the network otherwise.
- Uses SQLite by default. Set `ANNOT_DATABASE_URL` to a PostgreSQL URL for multi-user production use. Not yet tested against PostgreSQL.
- Password reset is done by an administrator. There is no email-based reset.
- Sessions last 8 hours by default (`ANNOT_TOKEN_TTL_MINUTES`).
- Uploads are stored on the local disk under the data folder. Back up that folder together with the database.
