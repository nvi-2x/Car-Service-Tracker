import sys
from PySide6.QtCore import Qt, QDate, QTime, QLocale
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QListWidget,
    QListWidgetItem, QPushButton, QDialog, QFormLayout, QLineEdit, QSpinBox,
    QDialogButtonBox, QMessageBox, QDateEdit, QTimeEdit, QGroupBox,
    QGridLayout, QCheckBox, QLabel, QMenu, QRadioButton,
)
from carlog import db

# Dates are saved as yyyy-MM-dd (sorts correctly) but shown like 15 Apr 2026.
# dd = 2-digit day, MMM = short month name, yyyy = 4-digit year.
DATE_DISPLAY = "dd MMM yyyy"
# Times are saved as 24-hour HH:mm (sorts correctly) but shown like 2:30 PM.
# h = hour without a leading zero (12-hour because of AP), mm = minutes, AP = AM/PM.
TIME_DISPLAY = "h:mm AP"
# Goes between the parts of each history line.
SEPARATOR = "   |   "
ENGLISH = QLocale(QLocale.Language.English)


def format_date(saved_date):
    """Turn a saved '2026-04-15' into '15 Apr 2026' for display."""
    date = QDate.fromString(saved_date, "yyyy-MM-dd")
    return ENGLISH.toString(date, DATE_DISPLAY)


def format_time(saved_time):
    """Turn a saved '14:30' into '2:30 PM' for display."""
    time = QTime.fromString(saved_time, "HH:mm")
    return ENGLISH.toString(time, TIME_DISPLAY)


def format_service_line(service_date, service_time, mileage, items):
    """One line of service history: '15 Dec 2026   |   2:30 PM   |   45,200 mi   |   ...'"""
    parts = [
        format_date(service_date),
        format_time(service_time),
        f"{mileage:,} mi",  # {mileage:,} formats 45200 as 45,200
        items,
    ]
    # "join" puts SEPARATOR between each part: "a   |   b   |   c"
    return SEPARATOR.join(parts)


def confirm(parent, title, message):
    """Ask a Yes/No question. No is the default, so pressing Enter is safe."""
    answer = QMessageBox.question(
        parent, title, message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


class CarDialog(QDialog):
    """Used for both adding and editing a car.
    car=None (the default) means "add"; pass a car's details to edit it."""

    def __init__(self, parent=None, car=None):
        super().__init__(parent)
        self.setWindowTitle("Edit car" if car else "Add car")

        self.nickname = QLineEdit()
        self.make = QLineEdit()
        self.model = QLineEdit()
        self.year = QSpinBox()
        self.year.setRange(1900, 2100)
        self.year.setValue(2020)
        self.vin = QLineEdit()
        self.vin.setMaxLength(17)
        self.vin.setPlaceholderText("Optional")

        if car:
            nickname, make, model, year, vin = car
            self.nickname.setText(nickname)
            self.make.setText(make or "")  # "or ''" turns a NULL (None) into empty text
            self.model.setText(model or "")
            self.year.setValue(year or 2020)
            self.vin.setText(vin or "")

        form = QFormLayout(self)
        form.addRow("Nickname", self.nickname)
        form.addRow("Make", self.make)
        form.addRow("Model", self.model)
        form.addRow("Year", self.year)
        form.addRow("VIN", self.vin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self):
        # Keep the dialog open (and what you typed) if the nickname is missing.
        if not self.nickname.text().strip():
            QMessageBox.warning(self, "Missing name", "Give the car a nickname.")
            return
        super().accept()

    def values(self):
        return (
            self.nickname.text().strip(),
            self.make.text().strip(),
            self.model.text().strip(),
            self.year.value(),
            self.vin.text().strip().upper(),
        )


class ServiceDialog(QDialog):
    """Used for both adding and editing a service entry.
    service=None means "add"; pass (date, time, mileage, items) to edit."""

    def __init__(self, car_id, car_name, last_mileage, parent=None, service=None):
        super().__init__(parent)
        self.car_id = car_id
        action = "Edit service" if service else "Add service"
        self.setWindowTitle(f"{action}: {car_name}")

        self.mileage = QSpinBox()
        self.mileage.setRange(0, 2_000_000)  # underscores just make big numbers readable
        self.mileage.setGroupSeparatorShown(True)
        self.mileage.setValue(last_mileage)

        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setLocale(ENGLISH)  # so MMM is always "Apr", not the system language
        self.date.setDisplayFormat(DATE_DISPLAY)

        self.time = QTimeEdit(QTime.currentTime())
        self.time.setLocale(ENGLISH)  # so AP shows as AM/PM
        self.time.setDisplayFormat(TIME_DISPLAY)

        # "Services" box: the checklist, then Other, then "Add to checklist".
        services_box = QGroupBox("Services")
        services_layout = QVBoxLayout(services_box)

        # The checkboxes live in their own grid so they can be rebuilt
        # when an item is added or removed.
        self.checklist_grid = QGridLayout()
        self.boxes = []  # list of (option_id, name, checkbox)
        services_layout.addLayout(self.checklist_grid)
        self.build_checklist()

        self.other = QLineEdit()
        self.other.setPlaceholderText("One-off, not saved to the list. Separate several with commas")
        other_row = QHBoxLayout()
        other_row.addWidget(QLabel("Other:"))
        other_row.addWidget(self.other)
        services_layout.addLayout(other_row)

        # Add an item to the checklist permanently.
        self.new_option = QLineEdit()
        self.new_option.setPlaceholderText("New checklist item")
        # Radio buttons with the same parent allow only one to be chosen.
        self.this_car_only = QRadioButton("This car only")
        self.this_car_only.setChecked(True)
        all_cars = QRadioButton("All cars")
        add_button = QPushButton("Add")
        add_button.clicked.connect(self.add_option)
        add_row = QHBoxLayout()
        add_row.addWidget(QLabel("Add to checklist:"))
        add_row.addWidget(self.new_option)
        add_row.addWidget(self.this_car_only)
        add_row.addWidget(all_cars)
        add_row.addWidget(add_button)
        services_layout.addLayout(add_row)
        services_layout.addWidget(QLabel("★ = this car only.  Right-click an item to remove it."))

        if service:
            self.fill_in(*service)

        form = QFormLayout(self)
        form.addRow("Current mileage", self.mileage)
        form.addRow("Date", self.date)
        form.addRow("Time", self.time)
        form.addRow(services_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def build_checklist(self, ticked=()):
        """(Re)create the checkboxes from the database, two per row.
        Names in `ticked` start ticked, so rebuilding doesn't lose your ticks."""
        for _, _, box in self.boxes:
            self.checklist_grid.removeWidget(box)
            box.deleteLater()  # tell Qt to delete the old checkbox
        self.boxes = []
        for index, (option_id, name, option_car_id) in enumerate(
            db.get_service_options(self.car_id)
        ):
            label = f"{name} ★" if option_car_id is not None else name
            box = QCheckBox(label)
            box.setChecked(name in ticked)
            # Right-click a checkbox to remove it. "option_id=option_id" makes this
            # lambda remember *this* item; without it, every box would use the last one.
            box.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            box.customContextMenuRequested.connect(
                lambda pos, option_id=option_id, name=name, box=box, car_only=option_car_id:
                    self.show_option_menu(box, pos, option_id, name, car_only)
            )
            self.boxes.append((option_id, name, box))
            # index // 2 is the row (whole-number division), index % 2 the column
            self.checklist_grid.addWidget(box, index // 2, index % 2)

    def checklist_names(self):
        return [name for _, name, _ in self.boxes]

    def ticked_names(self):
        return [name for _, name, box in self.boxes if box.isChecked()]

    def add_option(self):
        name = self.new_option.text().strip()
        if not name:
            return
        # Already on this car's checklist (ignoring capitals)? Just tick it.
        for _, existing, box in self.boxes:
            if existing.lower() == name.lower():
                box.setChecked(True)
                self.new_option.clear()
                return
        car_id = self.car_id if self.this_car_only.isChecked() else None
        db.add_service_option(name, car_id)
        self.build_checklist(ticked=self.ticked_names() + [name])
        self.new_option.clear()

    def show_option_menu(self, box, pos, option_id, name, car_only):
        menu = QMenu(self)
        remove = menu.addAction("Remove from checklist…")
        if menu.exec(box.mapToGlobal(pos)) != remove:
            return  # menu closed without choosing
        where = "this car's checklist" if car_only is not None else "the checklist for ALL cars"
        message = f"Remove \"{name}\" from {where}?\n\nPast service records keep it."
        if confirm(self, "Remove checklist item", message):
            db.delete_service_option(option_id)
            self.build_checklist(ticked=self.ticked_names())

    def fill_in(self, service_date, service_time, mileage, items):
        """Put a saved entry's values into the form, for editing."""
        self.date.setDate(QDate.fromString(service_date, "yyyy-MM-dd"))
        self.time.setTime(QTime.fromString(service_time, "HH:mm"))
        self.mileage.setValue(mileage)
        for _, name, box in self.boxes:
            box.setChecked(name in items)  # "in" checks if a value is in a list
        # Anything saved that isn't on the checklist goes back into Other.
        names = self.checklist_names()
        extras = [item for item in items if item not in names]
        self.other.setText(", ".join(extras))

    def accept(self):
        # Runs when Save is pressed, or Enter is pressed in a text box.
        # Enter in "Add to checklist" should add the item, not save the form.
        if self.new_option.hasFocus():
            self.add_option()
            return
        # Only close the dialog if something is ticked.
        if not self.items():
            QMessageBox.warning(self, "No services", "Tick at least one service, or fill in Other.")
            return
        super().accept()

    def items(self):
        # "Wipers, Headlight bulb" -> ["Wipers", "Headlight bulb"]; skip empty pieces
        extras = [part.strip() for part in self.other.text().split(",") if part.strip()]
        # dict.fromkeys drops repeats but keeps the order (in case an item is
        # both ticked and typed in Other).
        return list(dict.fromkeys(self.ticked_names() + extras))

    def values(self):
        return (
            self.date.date().toString("yyyy-MM-dd"),
            self.time.time().toString("HH:mm"),
            self.mileage.value(),
            self.items(),
        )


def edit_service_entry(parent, service_id, car_id, car_name):
    """Open the edit form for one entry. Returns True if it was saved.
    Shared by the main window's history list and the Manage services window."""
    dialog = ServiceDialog(car_id, car_name, 0, parent, service=db.get_service(service_id))
    if dialog.exec():
        db.update_service(service_id, *dialog.values())
        return True
    return False


def delete_service_entry(parent, service_id, line):
    """Ask, then delete one entry. Returns True if it was deleted."""
    if confirm(parent, "Delete service", f"Delete this entry?\n\n{line}"):
        db.delete_service(service_id)
        return True
    return False


class ManageServicesDialog(QDialog):
    """Lists one car's service entries, with buttons to edit or delete them."""

    def __init__(self, car_id, nickname, parent=None):
        super().__init__(parent)
        self.car_id = car_id
        self.nickname = nickname
        self.setWindowTitle(f"Services: {nickname}")
        self.resize(650, 400)

        self.service_list = QListWidget()
        self.service_list.itemDoubleClicked.connect(self.edit_service)

        edit_button = QPushButton("Edit…")
        edit_button.clicked.connect(self.edit_service)
        delete_button = QPushButton("Delete…")
        delete_button.clicked.connect(self.delete_service)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addWidget(edit_button)
        buttons.addWidget(delete_button)
        buttons.addStretch()  # empty space, pushes Close to the right
        buttons.addWidget(close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Double-click an entry to edit it"))
        layout.addWidget(self.service_list)
        layout.addLayout(buttons)

        self.refresh()

    def refresh(self):
        self.service_list.clear()
        for service_id, *details in db.get_services(self.car_id):
            # "*details" collects the rest of the row into a list
            item = QListWidgetItem(format_service_line(*details))
            item.setData(Qt.ItemDataRole.UserRole, service_id)
            self.service_list.addItem(item)

    def selected_service_id(self):
        item = self.service_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Nothing selected", "Select an entry first.")
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def edit_service(self):
        service_id = self.selected_service_id()
        if service_id is not None and edit_service_entry(self, service_id, self.car_id, self.nickname):
            self.refresh()

    def delete_service(self):
        service_id = self.selected_service_id()
        if service_id is None:
            return
        line = self.service_list.currentItem().text()
        if delete_service_entry(self, service_id, line):
            self.refresh()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Car Maintenance Log")
        self.resize(550, 550)

        self.car_list = QListWidget()
        self.car_list.currentItemChanged.connect(self.refresh_history)
        self.car_list.itemDoubleClicked.connect(self.add_service)
        # Right-click: Qt tells us where the click was (pos), we build the menu.
        self.car_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.car_list.customContextMenuRequested.connect(self.show_car_menu)

        add_car_button = QPushButton("Add car")
        add_car_button.clicked.connect(self.add_car)
        add_service_button = QPushButton("Add service")
        add_service_button.clicked.connect(self.add_service)

        buttons = QHBoxLayout()
        buttons.addWidget(add_car_button)
        buttons.addWidget(add_service_button)

        self.history_label = QLabel("Service history")
        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(self.edit_history_service)
        self.history_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.history_list.customContextMenuRequested.connect(self.show_service_menu)

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Cars (double-click to add a service, right-click to edit)"))
        layout.addWidget(self.car_list)
        layout.addLayout(buttons)
        layout.addWidget(self.history_label)
        layout.addWidget(self.history_list)

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

        self.refresh_cars()

    def refresh_cars(self, select_id=None):
        """Reload the car list. If select_id is given, select that car again."""
        self.car_list.clear()
        for car_id, nickname, year, make, model, vin in db.get_cars():
            text = f"{nickname}: {year} {make} {model}"
            if vin:
                text += f"  (VIN {vin})"
            item = QListWidgetItem(text)
            # Hidden data stored on the row, so we know which car it is later.
            item.setData(Qt.ItemDataRole.UserRole, car_id)
            item.setData(Qt.ItemDataRole.UserRole + 1, nickname)
            self.car_list.addItem(item)
            if car_id == select_id:
                self.car_list.setCurrentItem(item)
        self.refresh_history()

    def selected_car(self):
        """Return (car_id, nickname) of the selected car, or None."""
        item = self.car_list.currentItem()
        if item is None:
            return None
        return (
            item.data(Qt.ItemDataRole.UserRole),
            item.data(Qt.ItemDataRole.UserRole + 1),
        )

    def refresh_history(self):
        self.history_list.clear()
        car = self.selected_car()
        if car is None:
            self.history_label.setText("Service history")
            return
        car_id, nickname = car
        self.history_label.setText(
            f"Service history: {nickname}   (double-click to edit, right-click for more)"
        )
        for service_id, *details in db.get_services(car_id):
            item = QListWidgetItem(format_service_line(*details))
            item.setData(Qt.ItemDataRole.UserRole, service_id)  # hidden: which entry this is
            self.history_list.addItem(item)

    def selected_history_service_id(self):
        item = self.history_list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def show_service_menu(self, pos):
        item = self.history_list.itemAt(pos)  # the line under the mouse, or None
        if item is None:
            return
        self.history_list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Edit service…", self.edit_history_service)
        menu.addAction("Delete service…", self.delete_history_service)
        menu.exec(self.history_list.mapToGlobal(pos))

    def edit_history_service(self):
        service_id = self.selected_history_service_id()
        car = self.selected_car()
        if service_id is None or car is None:
            return
        car_id, nickname = car
        if edit_service_entry(self, service_id, car_id, nickname):
            self.refresh_history()

    def delete_history_service(self):
        service_id = self.selected_history_service_id()
        if service_id is None:
            return
        line = self.history_list.currentItem().text()
        if delete_service_entry(self, service_id, line):
            self.refresh_history()

    def show_car_menu(self, pos):
        item = self.car_list.itemAt(pos)  # the row under the mouse, or None
        if item is None:
            return
        self.car_list.setCurrentItem(item)  # menu acts on the car you right-clicked

        menu = QMenu(self)
        menu.addAction("Edit car…", self.edit_car)
        menu.addAction("Delete car…", self.delete_car)
        menu.addSeparator()
        menu.addAction("Manage services…", self.manage_services)
        # pos is relative to the list; mapToGlobal turns it into a screen position.
        menu.exec(self.car_list.mapToGlobal(pos))

    def add_car(self):
        dialog = CarDialog(self)
        if dialog.exec():
            db.add_car(*dialog.values())
            self.refresh_cars()

    def edit_car(self):
        car_id, _ = self.selected_car()
        dialog = CarDialog(self, car=db.get_car(car_id))
        if dialog.exec():
            db.update_car(car_id, *dialog.values())
            self.refresh_cars(select_id=car_id)

    def delete_car(self):
        car_id, nickname = self.selected_car()
        count = len(db.get_services(car_id))
        message = f"Delete {nickname}?"
        if count:
            message += f"\n\nThis also deletes its {count} service entr{'y' if count == 1 else 'ies'}."
        if confirm(self, "Delete car", message):
            db.delete_car(car_id)
            self.refresh_cars()

    def manage_services(self):
        car_id, nickname = self.selected_car()
        ManageServicesDialog(car_id, nickname, self).exec()
        self.refresh_history()  # show any edits made in that window

    def add_service(self):
        car = self.selected_car()
        if car is None:
            QMessageBox.information(self, "No car selected", "Select a car first.")
            return
        car_id, nickname = car
        dialog = ServiceDialog(car_id, nickname, db.get_last_mileage(car_id), self)
        if dialog.exec():
            db.add_service(car_id, *dialog.values())  # * unpacks the tuple into arguments
            self.refresh_history()


def main():
    """Start the app. Run it with:  python -m carlog  (or the .bat launcher)."""
    db.init_db()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
