"""Scene registry. Order here is the order of the number keys."""

from .banner import Banner
from .base import Context, Scene
from .camera_ascii import CameraAscii
from .contours import Contours
from .glitch import Glitch
from .grid_floor import GridFloor
from .hexdump import HexDump
from .kaleido import Kaleido
from .life import Life
from .matrix import Matrix
from .plasma import Plasma
from .pulse_build import PulseBuild
from .pulse_grid import PulseGrid
from .pulse_meter import PulseMeter
from .pulse_rings import PulseRings
from .pulse_scope import PulseScope
from .pulse_stars import PulseStars
from .pulse_tunnel import PulseTunnel
from .ridges import Ridges
from .rings import Rings
from .spectrum import Spectrum
from .starfield import Starfield
from .strobe import Strobe
from .text_scene import TextScene, slug
from .tunnel import Tunnel
from .video_ascii import VideoAscii
from .waveform import Waveform

SCENE_CLASSES = [
    Tunnel,
    Spectrum,
    CameraAscii,
    GridFloor,
    Rings,
    Strobe,
    Glitch,
    Ridges,
    Kaleido,
    Contours,
    Plasma,
    Matrix,
    Starfield,
    Waveform,
    HexDump,
    Life,
    Banner,
    VideoAscii,
    # The pulse pack (pulse_common.py): runs on the long-memory dynamics.
    PulseMeter,
    PulseRings,
    PulseTunnel,
    PulseBuild,
    PulseScope,
    PulseStars,
    PulseGrid,
]

SCENES_BY_NAME = {c.name: c for c in SCENE_CLASSES}

__all__ = ["Context", "Scene", "SCENE_CLASSES", "SCENES_BY_NAME",
           "TextScene", "slug"]
