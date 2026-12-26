<div align="center">

# MetroClass

**A Modern University Classroom Management System Built with Django & PostgreSQL**

Manage courses, attendance, timed quizzes, smart 60+40 gradebooks, CGPA transcripts, analytics, PDF previews, and full-text search — all in one responsive Light & Dark workspace.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-metroclass.onrender.com-6366f1?style=for-the-badge&logo=render&logoColor=white)](https://metroclass.onrender.com/)
[![Django](https://img.shields.io/badge/Django-6.0.7-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-00E599?style=for-the-badge&logo=postgresql&logoColor=black)](https://neon.tech/)
[![Tests](https://img.shields.io/badge/Tests-43%20Passing-059669?style=for-the-badge&logo=checkmarx&logoColor=white)](#testing)
[![Theme](https://img.shields.io/badge/UI-Light%20%26%20Dark-111827?style=for-the-badge)](#features)

[Live Site](https://metroclass.onrender.com/) · [Features](#features) · [Architecture](#architecture) · [Run Locally](#run-locally) · [Deployment](#deployment-render--neon)

</div>

---

## Live Demo

- **Production URL:** [https://metroclass.onrender.com/](https://metroclass.onrender.com/)
- **Database:** Fresh managed **PostgreSQL** on [Neon](https://neon.tech/) (Singapore region)
- **Try it:** Click **Sign Up** on the live site to create a **Teacher** or **Student** account and explore both workspaces.

> **Note:** Free-tier hosting spins down after inactivity; the first load may take a few seconds while the web service and Neon database wake up automatically.

---

## Features

| Module | Teacher Workspace | Student Workspace |
| --- | --- | --- |
| **Courses & Groups** | Create/edit/archive/delete courses with subject code, credits, semester (`1.1`–`4.3`), accent color, and batch groups. Confirm/remove enrolled students. | Join courses by 6-character code (including retakes), filter by semester (`All`, `1.1`, `1.2`, …), and search courses. |
| **Stream & Lectures** | Post announcements, upload lecture PDFs/files (`≤ 15 MB`) or external links. | View announcement carousel, preview PDFs inline, or download materials. |
| **Assignments** | Create assignments with custom marks (`1`–`60`), future `dd/mm/yyyy` deadline picker, attachments, and links. Auto-links to **Marks** as `Assignment 1`, `Assignment 2`, … | Submit, update, or remove submissions before deadline. View marks and written feedback. |
| **Timed Quizzes** | Build mixed **MCQ (2–10 flexible options)** + **Written** quizzes with scheduled **Start Time + Duration = Fixed End Time**. Auto-links to **Marks** as `Quiz 1`, `Quiz 2`, … One-click **`+5 / +10 / +15 min`** (or custom) time extensions. | Waiting countdown before start, server-locked timer while live (refreshing never resets it), instant score on submit, and answer review revealed only after end time. |
| **Smart Gradebook (60+40)** | Flexible continuous 60-mark columns + fixed 40-mark Final Exam. One-click preset chips, drag-and-drop column reordering, Publish/Hide per column, and unified group rules (**Best 1**, **Best 2 Avg**, **All Avg**, **Sum scaled**) with `Counts As` popups. | View published marks cleanly by category. Draft quizzes and unpublished columns stay strictly hidden. |
| **Attendance** | Mark `Present` / `Late (0.5)` / `Absent`, bulk mark all, edit/delete past sessions, and **auto-sync** straight to Marks with the `0.5` round-up rule (`6.49 → 6.50`, `6.51 → 7.00`). | Read-only attendance summary, percentage, calculated mark, and session history. |
| **Results & CGPA** | Credit-weighted UGC `4.00` scale grades with pass rules (`24/60` continuous, `16/40` final). | Read-only 4-year × 3-semester (`1.1`–`4.3`) transcript with per-semester SGPA, cumulative CGPA, and automatic retake replacement by `subject_code`. |
| **Class Calendar** | Monthly grid auto-showing assignments, quizzes, and custom events (`Class`, `CT`, `Exam/Viva`, `Deadline`, `Other`). Add/delete events with `Asia/Dhaka` timezone accuracy. | Monthly schedule showing enrolled courses, assignments, **published** quizzes, and events. |
| **Analytics Dashboard** | ORM-powered KPIs + Chart.js visuals respecting all group rules (`Counts As`, `Best 1`, etc.). | Personal progress, published percentages, CGPA, and course breakdowns. |
| **Notifications** | Automatic Django signal alerts for announcements, assignments, and published marks (in-app + Gmail SMTP when configured). | Unread badge, mark-read/mark-all-read, and safe same-origin redirect links. |
| **PDF.js Preview** | Preview lecture PDFs, assignment resources, and student submissions inline (`Prev`/`Next`, `Fit`/`Zoom`, keyboard arrows). | Preview lecture PDFs, resources, and own submissions inline (strictly isolated per student). |
| **Full-Text Search** | Multi-word search across courses, assignments, quizzes, lectures, updates, and calendar events with category filter tabs. | Same unified search bar + mobile drawer, strictly hiding draft quizzes and other users' courses. |
| **Modern UI** | Clean **Light & Dark** theme, logo-only brand header, custom offline `dd/mm/yyyy hh:mm AM/PM` picker, responsive across desktop, tablet, and phone. | Same responsive, accessible experience on every page. |

---

## Architecture

```mermaid
flowchart LR
    User["Browser (Desktop / Mobile)"] --> Render["Render Web Service (Gunicorn + WhiteNoise)"]
    Render --> Django["Django 6.0.7 (Split Settings)"]
    Django --> Core["core — Search, PDF.js, UI"]
    Django --> Accounts["accounts — Auth, Roles, Profiles"]
    Django --> Courses["courses — Courses, Lectures, Assignments"]
    Django --> Gradebook["gradebook — 60+40 Marks, CGPA, Analytics"]
    Django --> Attendance["attendance — Sessions & Auto-Sync"]
    Django --> Quiz["quiz — Scheduled MCQ & Written"]
    Django --> Calendar["classcalendar — Monthly Schedule"]
    Django --> Notif["notifications — Signals & Email"]
    Django --> DB[("Neon PostgreSQL (SQLite locally)")]
```

---

## Project Structure

```text
metroclass/
├── accounts/           # Custom User model, auth, roles, profile, dashboards
├── attendance/         # Attendance sessions, 0.5 round-up scoring, Marks auto-sync
├── classcalendar/      # Monthly calendar merging assignments, quizzes, and events
├── core/               # Home, PDF.js preview, global search, metro-clean.css, date-time picker
├── courses/            # Courses, batch groups, enrollments, stream, lectures, assignments
├── gradebook/          # 60+40 gradebook, group rules, drag-and-drop, CGPA transcript, analytics
├── notifications/      # Django signals, in-app notifications, SMTP email alerts
├── quiz/               # Scheduled MCQ (2–10 options) + Written quizzes, extra-time controls
├── metroclass/
│   ├── settings/
│   │   ├── __init__.py     # Auto-selects local or production settings
│   │   ├── base.py         # Shared settings, .env loader, DATABASE_URL parser
│   │   ├── local.py        # Local development settings (DEBUG=True)
│   │   └── production.py   # HTTPS, HSTS, WhiteNoise, Render hostname support
│   ├── urls.py
│   └── wsgi.py
├── build.sh            # Render build script (install, collectstatic, migrate)
├── requirements.txt
├── .env.example
└── manage.py
```

---

## Tech Stack

- **Backend:** Python 3, Django `6.0.7`, Gunicorn
- **Database:** PostgreSQL ([Neon](https://neon.tech/)) in production · SQLite for local development
- **Static Files:** WhiteNoise (`CompressedStaticFilesStorage`)
- **Frontend:** HTML5, CSS3 (`metro-clean.css` Light/Dark theme), Vanilla JavaScript, Bootstrap 5, Chart.js, PDF.js
- **Hosting & CI:** [Render](https://render.com/) + [Neon](https://neon.tech/) + GitHub

---

## Security Highlights

- Role-based access control (`@login_required` + teacher/owner/student checks on every private view)
- State-changing endpoints protected with `@require_POST` and Django CSRF tokens
- Safe file upload validation (`15 MB` limit; blocks `.html`, `.svg`, `.js`, `.php`, `.py`, `.sh`, `.exe`, etc.)
- Secure route-based PDF preview (`/preview/<kind>/<id>/`) — never accepts arbitrary URLs
- Strict student privacy (draft quizzes hidden in Classwork, Marks, Calendar, and Search; submissions isolated per student)
- Open-redirect protection on notifications via `url_has_allowed_host_and_scheme`
- Server-enforced quiz start/end windows, answer reveal lock until end time, and `IntegrityError` double-submit protection
- Production security hardening in `production.py`: `DEBUG=False`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT`, HSTS, `SECURE_CONTENT_TYPE_NOSNIFF`, and `X_FRAME_OPTIONS="DENY"`
- Zero secrets committed to Git (`.env`, `db.sqlite3`, `staticfiles/`, and `media/` are gitignored)

---

## Environment Variables

Copy `.env.example` to `.env` for local overrides (all variables use safe defaults locally):

| Variable | Purpose | Default / Example |
| --- | --- | --- |
| `DJANGO_ENV` | Selects `local` or `production` settings | `local` |
| `DJANGO_DEBUG` | Enables/disables debug mode | `True` *(forced `False` in production)* |
| `DJANGO_SECRET_KEY` | Django cryptographic signing key | Long random string in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hostnames | Auto-includes `RENDER_EXTERNAL_HOSTNAME` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated trusted HTTPS origins | Auto-includes Render HTTPS origin |
| `DATABASE_URL` | PostgreSQL connection URL | Leave blank for SQLite; `postgresql://...` for Neon |
| `DB_CONN_MAX_AGE` | Connection pool lifetime in seconds | `0` recommended for Neon `-pooler` URL |
| `EMAIL_HOST_USER` | Gmail address for SMTP alerts *(optional)* | Console backend if empty |
| `EMAIL_HOST_PASSWORD` | Gmail 16-letter App Password *(optional)* | Console backend if empty |

---

## Run Locally

```bash
git clone https://github.com/thatmehedi/metroclass.git
cd metroclass
python -m venv venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source venv/bin/activate
```

Install dependencies, migrate, and start the server:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser.

---

## Testing

Run the full automated Django test suite (**43 tests** covering auth, courses, gradebook, CGPA/retakes, analytics, attendance sync, scheduled quizzes, flexible MCQ options, Classwork-to-Marks auto-linking, calendar, PDF preview permissions, global search privacy, upload security, and split settings/PostgreSQL URL parsing):

```bash
python manage.py check
python manage.py check --settings=metroclass.settings.production
python manage.py test
```

Latest result: **`Ran 43 tests — OK`** (`System check identified no issues`).

---

## Deployment (Render + Neon)

1. **Database ([Neon](https://neon.tech/)):** Create a free PostgreSQL project (`Singapore`), choose **Just Postgres**, and copy the connection string (`postgresql://...`).
2. **Web Service ([Render](https://render.com/)):** Connect `thatmehedi/metroclass`, select **Singapore** region and **Free** plan, and configure:
   - **Build Command:** `bash build.sh`
   - **Start Command:** `gunicorn metroclass.wsgi:application`
3. **Environment Variables:** Set `DJANGO_ENV=production`, `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, `DATABASE_URL` (Neon URL), and `DB_CONN_MAX_AGE=0`.
4. Every push to `main` automatically rebuilds, collects static files, runs migrations, and redeploys.

> **Note:** On Render's free tier, uploaded `media/` files are stored on ephemeral disk and reset on restart/redeploy. All database records in Neon PostgreSQL are permanently persisted.

---

<div align="center">

Built by **[Mehedi Hasan](https://github.com/thatmehedi)** · University Project (Group ID: `232-115-005`)

</div>
