"""Native desktop controls for the local Deep-Live-Cam studio."""
import sys
from pathlib import Path

import cv2
from PySide6.QtCore import Qt, QTimer, QUrl, QRectF
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap, QPen, QRadialGradient
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton, QSlider, QVBoxLayout, QWidget)

from .media import OUTPUT, Options, Session
from .platforms import camera_backend
from .voice import HOME
from .version import VERSION

ALIGN = Qt.AlignmentFlag.AlignCenter
MINT = "#68e5c2"


def label(text, style=""):
    obj = QLabel(text)
    obj.setStyleSheet(style)
    return obj


def row(parent, *widgets):
    line = QHBoxLayout()
    line.setSpacing(10)
    for widget in widgets:
        if widget is None:
            line.addStretch()
        elif isinstance(widget, tuple):
            line.addWidget(*widget)
        else:
            line.addWidget(widget)
    parent.addLayout(line)
    return line


def panel(parent, gap=10):
    box = QFrame()
    box.setObjectName("panel")
    parent.addWidget(box)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(gap)
    return layout


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.image = None
        self.setMinimumSize(370, 210)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#080c12"))
        if self.image:
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            p.drawImage(QRectF((self.width()-size.width())/2, (self.height()-size.height())/2,
                               size.width(), size.height()), self.image)
            return
        x, y = self.width()/2, self.height()/2 - 22
        p.translate(x, y)
        bg = QRadialGradient(0, 0, max(x, y))
        bg.setColorAt(0, QColor("#1a3439"))
        bg.setColorAt(1, QColor("#0c1119"))
        p.fillRect(QRectF(-x, -y, 2*x, 2*y+44), bg)
        p.setPen(QColor("#213039"))
        for i in range(-12, 13):
            for j in range(-7, 8):
                p.drawPoint(i*34, j*34)
        for a in (-1, 1):
            for b in (-1, 1):
                p.setPen(QPen(QColor(MINT), 2))
                p.drawLine(a*42, b*38, a*42, b*24)
                p.drawLine(a*42, b*38, a*28, b*38)
        for i, h in enumerate([6, 13, 8, 22, 15, 6, 11]):
            p.setPen(QPen(QColor(MINT), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine((i-3)*8, -h, (i-3)*8, h)
        p.setPen(QColor("#e1eaed"))
        p.drawText(QRectF(-200, 51, 400, 26), ALIGN, "选择输入源，开始预览")


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        QApplication.setApplicationName("BobCam")
        QApplication.setApplicationVersion(VERSION)
        self.setWindowTitle("BobCam  /  实时音视频工作台")
        self.setMinimumSize(960, 665)
        self.resize(min(1190, self.screen().availableGeometry().width()-24),
                    min(760, self.screen().availableGeometry().height()-48))
        self.job = None
        self.closing = False
        self.setStyleSheet(Path(__file__).with_name("studio.qss").read_text(encoding="utf8"))
        body = QWidget()
        self.setCentralWidget(body)
        wrap = QVBoxLayout(body)
        wrap.setContentsMargins(20, 12, 20, 12)
        wrap.setSpacing(14)
        mark = QPixmap(34, 34)
        mark.fill(Qt.GlobalColor.transparent)
        p = QPainter(mark)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(MINT))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 0, 34, 34, 9, 9)
        p.setPen(QPen(QColor("#10242a"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i, h in enumerate([4, 9, 5, 7]):
            p.drawLine(9+i*5, 17-h, 9+i*5, 17+h)
        p.end()
        self.setWindowIcon(QIcon(mark))
        icon = QLabel()
        icon.setPixmap(mark)
        self.state = label("●   待机", "color:#68e5c2;font-weight:bold")
        self.folder = QPushButton("打开录制目录")
        self.folder.clicked.connect(self.open_folder)
        row(wrap, icon, label("BobCam", "font:700 21px 'Segoe UI'"),
            label("  /   实时音视频", "color:#95a4b9"), None, self.state, self.folder)
        main = QHBoxLayout()
        main.setSpacing(16)
        wrap.addLayout(main, 1)
        left = QVBoxLayout()
        main.addLayout(left, 1)
        canvas = panel(left)
        self.detect = label("等待输入")
        self.fps = label("0.0 FPS", "color:#68e5c2;font:14px Consolas")
        row(canvas, label("节目画面", "font-weight:bold"), None, self.detect, self.fps)
        self.preview = Preview()
        canvas.addWidget(self.preview, 1)
        self.bars = []
        for name in ("输入", "输出"):
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            self.bars.append(bar)
            row(canvas, label(name, "color:#93a2b4;font-size:12px"), (bar, 1))
        self.note = label("测试信号不会打开摄像头或麦克风。请仅使用已获授权的素材。",
                          "color:#a4b4c9; font-size:12px")
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(36)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.copy_error = QPushButton("复制完整错误")
        self.copy_error.clicked.connect(self.copy_details)
        self.copy_error.hide()
        row(left, (self.note, 1), self.copy_error)
        self.play = QPushButton("▶   开始预览")
        self.play.setObjectName("play")
        self.record = QPushButton("●   开始录制")
        self.record.setObjectName("record")
        self.play.clicked.connect(lambda: self.toggle(False))
        self.record.clicked.connect(lambda: self.toggle(True))
        row(left, (self.play, 1), (self.record, 1))
        side = QWidget()
        side.setFixedWidth(350)
        main.addWidget(side)
        right = QVBoxLayout(side)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        a = panel(right, 6)
        refresh = QPushButton("刷新设备")
        refresh.clicked.connect(self.devices)

        row(a, self.title("01    视频输入"), None, refresh)
        self.camera = self.combo(a, "来源")
        self.clip = QPushButton("选择本地视频")
        self.clip.clicked.connect(self.select_clip)

        self.resolution = QComboBox()
        self.resolution.addItem("720p", (1280, 720))
        self.resolution.addItem("1080p", (1920, 1080))
        row(a, (self.clip, 1), self.resolution)
        self.virtual = QCheckBox("输出至虚拟摄像头（需已有驱动）")
        a.addWidget(self.virtual)

        b = panel(right, 7)
        b.addWidget(self.title("02    人脸替换"))
        self.face = self.combo(b, "照片")
        self.face.addItem("关闭换脸", "")
        self.add_file_button(b, self.face, "导入人脸照片", "照片 (*.jpg *.jpeg *.png *.webp)")
        self.slider(b, "融合", "strength", 0, 100, 100, "%")
        c = panel(right, 6)
        c.addWidget(self.title("03    声音处理"))
        self.mic = self.combo(c, "输入")
        self.sink = self.combo(c, "监听")
        self.sink.setToolTip("请选择耳机或虚拟音频线的播放端，避免麦克风啸叫")
        self.voice = self.combo(c, "音色")
        self.voice.addItem("原声 / 普通变调", "")
        sample = HOME / "JVNV_F1.pth"
        if sample.exists():
            self.voice.addItem("AI  ·  JVNV_F1  /  RVC v2", str(sample))
        self.add_file_button(c, self.voice, "导入 RVC v2 音色", "RVC v2 (*.pth)")
        self.slider(c, "音调", "pitch", -12, 12, 0, " 半音")
        self.slider(c, "增益", "gain", -24, 12, 0, " dB")
        self.slider(c, "录音延迟", "delay", -500, 500, 0, " ms")

        self.routes = dict(source=self.camera, mic=self.mic, monitor=self.sink,
                           portrait=self.face, model=self.voice, size=self.resolution,
                           virtual=self.virtual)
        self.devices()
        for name, box in self.routes.items():
            signal = box.toggled if box is self.virtual else box.currentIndexChanged
            signal.connect(lambda _, key=name: self.route_changed(key))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(33)

    @staticmethod
    def title(text):
        return label(text, "font-size:14px;font-weight:bold;color:#b6f3df")

    def combo(self, layout, name):
        box = QComboBox()
        box.setMinimumWidth(80)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

        row(layout, label(name), (box, 1))
        return box

    def slider(self, layout, name, attr, lo, hi, value, unit):
        box = QSlider(Qt.Orientation.Horizontal)
        box.setRange(lo, hi)
        text = label("", "color:#b6c6dc;font:13px Consolas")
        text.setFixedWidth(58)
        text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def change(v):
            text.setText(str(v) + unit)
            if self.job:
                setattr(self.job.o, attr, v)

        box.valueChanged.connect(change)
        box.setValue(value)
        change(value)
        setattr(self, attr, box)
        row(layout, label(name), (box, 1), text)

    def show_note(self, text):
        self.note.setText(text)
        self.note.setToolTip("")
        self.note.setStyleSheet("color:#a4b4c9;font-size:12px")
        self.copy_error.hide()

    def route_changed(self, key):
        if not self.job or self.job.stop.is_set():
            return
        box = self.routes[key]
        value = box.isChecked() if box is self.virtual else box.currentData()
        self.job.choose(key, value)

    def revert(self, key, requested, previous, reason):
        box = self.routes[key]
        current = box.isChecked() if box is self.virtual else box.currentData()
        if current != requested:
            return
        blocked = box.blockSignals(True)
        try:
            if box is self.virtual:
                box.setChecked(previous)
            else:
                box.setCurrentIndex(box.findData(previous))
        finally:
            box.blockSignals(blocked)
        self.report_error("切换失败，已保留原设置。" + reason)

    def devices(self):
        boxes = (self.camera, self.mic, self.sink)
        selected = [(box.currentIndex(), box.currentData(), box.currentText()) for box in boxes]
        files = [(self.camera.itemText(i), self.camera.itemData(i)) for i in range(self.camera.count())
                 if isinstance(self.camera.itemData(i), str)]
        for box in boxes:
            box.blockSignals(True)
        try:
            self.discover()
            for text, path in files:
                self.camera.addItem(text, path)
            for box, (index, value, text) in zip(boxes, selected):
                if index >= 0:
                    match = box.findData(value)
                    if match < 0 and self.job:
                        box.addItem(text, value)
                        match = box.count() - 1
                    if match >= 0:
                        box.setCurrentIndex(match)
        finally:
            for box in boxes:
                box.blockSignals(False)

    def discover(self):
        self.show_note("测试信号不会打开摄像头或麦克风。请仅使用已获授权的素材。")
        errors = []
        for combo in (self.camera, self.mic, self.sink):
            combo.clear()
        self.camera.addItem("测试画面", -1)
        self.mic.addItem("测试音 · 220 Hz", -1)
        self.mic.addItem("关闭输入", None)
        self.sink.addItem("关闭监听", None)
        try:
            from cv2_enumerate_cameras import enumerate_cameras
            for cam in enumerate_cameras(camera_backend(cv2)):
                self.camera.addItem(cam.name, cam.index)
            if self.camera.count() == 1:
                self.note.setText("未检测到摄像头。可用测试信号预览，或选择本地视频。声音取自右侧输入。")
        except Exception as exc:
            errors.append(f"摄像头枚举失败\n{exc}")
        try:
            import sounddevice as sd
            apis = sd.query_hostapis()
            for d in sd.query_devices():
                name = d["name"] + " · " + apis[d["hostapi"]]["name"]
                if d["max_input_channels"]:
                    self.mic.addItem(name, d["index"])
                if d["max_output_channels"]:
                    self.sink.addItem(name, d["index"])
        except Exception as exc:
            errors.append(f"音频设备枚举失败\n{exc}")
        if errors:
            self.report_error("\n".join(errors))

    def add_file_button(self, layout, box, title, filters):
        btn = QPushButton("＋  " + title)

        layout.addWidget(btn)
        btn.clicked.connect(lambda: self.pick(box, title, filters))

    def select_clip(self):
        self.pick(self.camera, "选择本地视频", "视频 (*.mp4 *.mkv *.mov *.avi *.webm)")
        self.show_note("本地视频只提供画面。请在声音输入处选择麦克风、测试音或关闭输入。")

    def pick(self, box, title, filters):
        path, _ = QFileDialog.getOpenFileName(self, title, "", filters)
        if path:
            if box.findData(path) < 0:
                box.addItem(Path(path).name, path)
            box.setCurrentIndex(box.findData(path))

    def open_folder(self):
        OUTPUT.mkdir(exist_ok=True, parents=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(OUTPUT)))

    def toggle(self, record):
        if self.job:
            self.job.stop.set()
            self.play.setEnabled(False)
            self.show_status("正在停止")
            return
        src = self.camera.currentData()
        o = Options(camera=src if isinstance(src, int) else -1,
                    video=src if isinstance(src, str) else "",
                    mic=self.mic.currentData(), monitor=self.sink.currentData(),
                    portrait=self.face.currentData(), model=self.voice.currentData(),
                    virtual=self.virtual.isChecked(), record=record, size=self.resolution.currentData(),
                    pitch=self.pitch.value(), gain=self.gain.value(), strength=self.strength.value(),
                    delay=self.delay.value())
        if o.mic is None and (o.model or o.monitor is not None):
            self.show_note("要变声或监听，请先打开声音输入。")
            return
        self.job = job = Session(o)
        self.show_note("未检测到人脸时输出原画。请仅使用已授权素材，监听建议使用耳机。")
        self.record.setEnabled(False)
        self.resolution.setEnabled(not record)
        self.resolution.setToolTip("当前 MP4 分辨率在录制开始时确定" if record else "")
        self.play.setText("■   停止并保存" if record else "■   停止预览")
        self.show_status("正在启动")
        job.status.connect(self.show_status)
        job.stats.connect(self.show_stats)
        job.meter.connect(self.level)
        job.saved.connect(lambda path: self.show_note("已保存   " + Path(path).name))
        job.error.connect(self.report_error)
        job.rejected.connect(self.revert)
        job.finished.connect(self.done)
        job.start()

    def show_status(self, message):
        self.state.setText("●   " + message)
        self.state.setStyleSheet("color:#ff818c" if "录制" in message else "color:#68e5c2")

    def report_error(self, message):
        print(message, file=sys.stderr)
        self.note.setToolTip(message)
        self.note.setStyleSheet("color:#ff9a9a")
        if "_CoreMedia" in message or "Mac 媒体组件加载失败" in message:
            summary = "Mac 媒体组件加载失败。请复制完整错误并检查 BobCam 版本。"
        else:
            summary = message.strip().splitlines()[0] if message.strip() else "设备或采集异常"
            if len(summary) > 60:
                summary = summary[:59] + "…"
        self.note.setText(summary)
        self.copy_error.setText("复制完整错误")
        self.copy_error.show()

    def copy_details(self):
        QApplication.clipboard().setText(self.note.toolTip())
        self.copy_error.setText("已复制")

    def show_stats(self, fps, name):
        self.fps.setText(f"{fps:.1f} FPS")
        self.detect.setText(name)

    def level(self, a, b):
        for bar, peak in zip(self.bars, [a, b]):
            bar.setValue(min(100, round(peak**.5 * 100)))

    def update_frame(self):
        if self.job and self.job.preview is not None:
            self.preview.image = self.job.preview
            self.preview.update()

    def done(self):
        self.job.deleteLater()
        self.job = None
        self.preview.image = None
        self.preview.update()
        self.play.setText("▶   开始预览")
        self.show_status("待机")
        self.show_stats(0, "等待输入")
        self.level(0, 0)
        self.resolution.setToolTip("")
        for obj in (self.resolution, self.record, self.play):
            obj.setEnabled(True)
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.job:
            self.closing = True
            self.toggle(False)
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Studio()
    window.show()
    sys.exit(app.exec())
