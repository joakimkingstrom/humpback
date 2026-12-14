"""The ffmpeg the tests make and look into their files with: the complete one imageio-ffmpeg
brings (a development dependency). The app's own (`ffmpeg_exe`) may be the images' trimmed
build, set with FFMPEG_PATH, which has nothing to make a tone with: the tests then check that
build does everything the app asks of it."""

import imageio_ffmpeg


def full_ffmpeg() -> str:
    return str(imageio_ffmpeg.get_ffmpeg_exe())
