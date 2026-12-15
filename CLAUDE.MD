# Car Maintenance Log

Desktop app built with Python, PySide6 (GUI) and SQLite.
- db.py: all database code (no GUI code here)
- app.py: the PySide6 window; talks to the database only through db.py
- carlog.db: local data, git-ignored

## Planned features (build in this order)
1. Layout: car list on the left, selected car's service history table on the right
2. Add service: date, mileage, service type, location, notes, checklist of parts changed
3. History shows miles since the previous service (calculated in SQL, not stored)
4. Reminders: service intervals per car, show what's due soon
5. Later: costs, receipts, CSV export, package as .exe

## How to work with me
I'm learning Python. I know programming logic but I'm new to Python syntax, classes and GUIs.
- Use Plan mode for new features and explain the plan before editing
- Explain new concepts briefly when you introduce them
- Keep changes small, one feature at a time, so I can test and commit between steps