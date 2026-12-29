"""Android-only helper: the way from the app's Kotlin to server/phone.py, and opening a picture with Android's own
functions, because an app has no FFmpeg. It reads a file of this phone and makes no network calls. Runs only inside the
app, whose Python (Chaquopy) lets Java's classes be imported by their names; android/app tests it on a phone."""
from pathlib import Path


def call(name: str, packed) -> bytes:
    """One of the functions of server/phone.py. Java's bytes come as an array of Java's, which only bytes() takes."""
    from ...server import phone
    return getattr(phone, name)(bytes(packed))


def open_picture(path: Path, width: int, columns: int) -> tuple[int, int, bytes]:
    """The picture scaled to `width` with an even height, as FFmpeg's scale=WIDTH:-2 does it, and of that the left
    `columns`: how wide and how high they are, and their pixels as red, green, blue. ValueError when it is no
    picture."""
    from android.graphics import Bitmap, BitmapFactory
    from java import jarray, jbyte
    from java.nio import ByteBuffer
    picture = BitmapFactory.decodeFile(str(path))
    if picture is None:
        raise ValueError(f"그림을 열 수 없습니다: {path.name}")
    height = 2 * round(picture.getHeight() * width / picture.getWidth() / 2)
    if (picture.getWidth(), picture.getHeight()) != (width, height):
        picture = Bitmap.createScaledBitmap(picture, width, height, True)
    left = Bitmap.createBitmap(picture, 0, 0, columns, height).copy(Bitmap.Config.ARGB_8888, False)
    pixels = jarray(jbyte)(columns * height * 4)
    left.copyPixelsToBuffer(ByteBuffer.wrap(pixels))  # red, green, blue and how opaque it is
    raw = bytes(pixels)
    rgb = bytearray(columns * height * 3)
    for colour in range(3):
        rgb[colour::3] = raw[colour::4]
    return columns, height, bytes(rgb)
