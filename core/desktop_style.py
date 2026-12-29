"""Shared, light Qt palette for Windows, macOS and Linux."""
STYLE = """
QMainWindow, QWidget#root { background: #F0F4F6; }
QWidget { color: #243846; font-size: 14px; }
QFrame#card, QFrame#header, QFrame#results {
  background: #FFFFFF; border: 1px solid #DCE5EA; border-radius: 14px;
}
QFrame#header { border-width: 0 0 1px 0; border-radius: 0; }
QLabel#brand { font-size: 24px; font-weight: 700; color: #103A3C; }
QLabel#muted, QLabel#hint, QLabel#caption { color: #5C7181; font-size: 13px; }
QLabel#caption { font-weight: 500; }
QLabel#version { color: #0C6A5F; background: #E2F4EE; font-size: 12px;
                font-weight: 600; padding: 3px 8px; border-radius: 6px; }
QLabel#section { color: #163242; font-weight: 600; font-size: 16px; }
QLabel#metric, QLabel#count { color: #183442; font-size: 24px; font-weight: 600; }
QLabel#count { color: #07786C; }
QLabel#zoom { color: #384F5F; font-size: 13px; font-weight: 600; }
QLabel#dot { background-color: #18A48C; border-radius: 4px; }
QLabel#dot[busy="true"] { background-color: #E7A638; }
QPushButton, QComboBox, QLineEdit, QAbstractSpinBox {
    background: #FFFFFF; border: 1px solid #D2DFE3; border-radius: 8px;
    padding: 6px 10px; min-height: 22px; }
QLineEdit, QAbstractSpinBox { background: #F7F9FB; border-color: #DCE5EA; color: #1E3746; }
QLineEdit:focus, QAbstractSpinBox:focus { border-color: #0C9584; background: white; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    width: 20px; border: none; background: #EFF4F6; margin-right: 1px; }
QAbstractSpinBox::up-button { border-top-right-radius: 7px; margin-top: 1px; }
QAbstractSpinBox::down-button { border-bottom-right-radius: 7px; margin-bottom: 1px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: #D8ECE7; }
QComboBox { background: transparent; border-color: transparent; padding: 4px 3px;
            font-weight: 600; min-height: 20px; }
QPushButton { font-weight: 500; }
QPushButton#small, QPushButton#tool, QPushButton#tab, QPushButton#link, QPushButton#nav {
    font-size: 13px; min-height: 19px; padding: 5px 9px; border-radius: 6px;
}
QPushButton#tool, QPushButton#link, QPushButton#nav {
    background: transparent; border: 1px solid transparent; color: #435969; }
QPushButton#nav { font-size: 14px; padding: 7px 9px; }
QPushButton#tool { padding: 5px; }
QPushButton#link { color: #087267; }
QPushButton#tab { padding: 3px 12px; background: transparent; color: #546A77; border: 1px solid transparent; }
QPushButton:hover, QComboBox:hover, QPushButton#small:hover, QPushButton#nav:hover,
QPushButton#tool:hover, QPushButton#link:hover, QPushButton#tab:hover {
    background: #EAF5F2; border-color: #B7DCD4; color: #09665F;
}
QPushButton:pressed, QPushButton:checked { background: #DCF3ED; color: #056C62; border-color: #77BAAE; }
QFrame#switch { background: #EDF2F5; border-radius: 9px; }
QPushButton#tab:checked { background: white; color: #006D64; border: 1px solid #D6E3E6; font-weight: 600; }
QPushButton#primary, QPushButton#accent { min-height: 26px; font-weight: 600; }
QPushButton#primary { background: #08786F; border-color: #08786F; color: white; }
QPushButton#primary:hover { background: #03655D; border-color: #03655D; }
QPushButton#primary:pressed { background: #064F47; }
QPushButton#accent { background: #E3F5F0; color: #086B60; border-color: #C4EAE0; }
QPushButton#accent:hover { background: #D3F0E8; border-color: #8ECCC1; }
QPushButton#primary:focus, QPushButton#accent:focus, QPushButton:focus, QComboBox:focus {
    border-color: #46B9AC; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#accent:disabled, QPushButton#small:disabled {
    background: #F1F4F6; color: #8799A3; border-color: #E4EBEE; }
QPushButton#tool:disabled, QPushButton#link:disabled, QPushButton#nav:disabled {
    background: transparent; border-color: transparent; color: #8B9BA4; }
QLineEdit:disabled, QAbstractSpinBox:disabled, QCheckBox:disabled { color: #93A0A7; }
QCheckBox { spacing: 8px; min-height: 21px; }
QCheckBox::indicator { width: 15px; height: 15px; background: white; border: 1px solid #B5C6CF; border-radius: 5px; }
QCheckBox::indicator:checked { background: #087E71; border-color: #087E71; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: #29A898; }
QCheckBox::indicator:disabled:checked { background: #94A7B1; border-color: #94A7B1; }
QSlider::groove:horizontal { height: 4px; background: #DBE5E9; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #69BCAF; border-radius: 2px; }
QSlider::handle:horizontal {
    background: white; width: 12px; margin: -6px 0; border: 2px solid #08796F; border-radius: 8px; }
QSlider::handle:horizontal:disabled { border-color: #BDCBD0; }
QSlider::sub-page:horizontal:disabled { background: #DBE5E9; }
QGraphicsView#viewer { background: #172730; border: none; border-radius: 8px; }
QFrame#empty { background: #FAFDFC; border: 1px dashed #BCD6D0; border-radius: 11px; }
QLabel#dropTitle { font-size: 23px; color: #14383C; font-weight: 600; }
QLabel#dropText { font-size: 14px; color: #627B83; }
QFrame#rule, QFrame#divider { background: #E3EBEF; border: none; }
QFrame#rule { max-height: 1px; min-height: 1px; }
QFrame#divider { max-width: 1px; min-width: 1px; }
QScrollArea#settings, QWidget#controls { background: transparent; border: none; }
QListWidget#measurements { background: #F6FAFA; border: 1px solid #DAE8E7;
                          border-radius: 9px; color: #135C56; padding: 4px; }
QListWidget#measurements::item { padding: 6px 8px; }
QScrollBar:vertical { width: 6px; background: transparent; }
QScrollBar::handle:vertical { background: #C4D2D9; border-radius: 3px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QProgressBar { border: 0; background: #D8E4E8; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: #08786F; }
QToolTip { background: white; color: #183242; border: 1px solid #CBD6DC; padding: 4px; }
QMenu { background: white; padding: 5px; border: 1px solid #DCE5EA; }
QMenu::item { padding: 8px 16px; border-radius: 5px; }
QMenu::item:selected { background: #E2F4EE; color: #0C6A5F; }
QMenu::item:disabled { color: #93A0A7; }
QMenu::separator { height: 1px; background: #E3EBEF; margin: 4px 8px; }
QTableWidget { background: white; alternate-background-color: #F5F9FA; gridline-color: #E0EAED;
  border: 1px solid #D6E3E7; selection-background-color: #CBEDE6; selection-color: #124B44; }
QHeaderView::section { background: #E4F1F0; color: #145C55; font-weight: 600;
  border: none; padding: 6px; }
"""
