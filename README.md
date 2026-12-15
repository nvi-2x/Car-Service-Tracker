# Car Service Tracker

A desktop app for keeping a maintenance log for your cars, built with Python, PySide6 and SQLite.

- Add cars, with an optional VIN
- Log services with date, time, mileage and a checklist of what was done
- Add your own checklist items, for every car or for one car only
- Edit or delete cars and service records by right-clicking or double-clicking them

## Running it

Install the one dependency:

```
pip install -r requirements.txt
```

Then double-click **`Car Maintenance Log.bat`** (Windows), or run this from the project folder:

```
python -m carlog
```

Your data is saved in `data/carlog.db`. That folder is created the first time you run the app and is not part of the repository.

## Project layout

```
carlog/        the app's code
  app.py       the window and dialogs
  db.py        all database code
data/          your local database (not in git)
```
