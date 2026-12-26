"""The microphone without the sound of the speakers: the PipeWire module echo-cancel in a separate process.

Creates the source vibedive-mic. The default microphone of the system does not change, the PipeWire configs are not touched.
"""

from __future__ import annotations

import os
import subprocess
import time

from .config import RUN, tied
from .lang import tr

CONF = """context.properties = {{ log.level = 1 }}
context.spa-libs = {{ audio.convert.* = audioconvert/libspa-audioconvert support.* = support/libspa-support }}
context.modules = [
  {{ name = libpipewire-module-rt args = {{ nice.level = -11 }} flags = [ ifexists nofail ] }}
  {{ name = libpipewire-module-protocol-native }}
  {{ name = libpipewire-module-client-node }}
  {{ name = libpipewire-module-adapter }}
  {{ name = libpipewire-module-echo-cancel args = {{
      library.name = aec/libspa-aec-webrtc
      monitor.mode = true
      audio.channels = 1
      audio.position = [ MONO ]
      aec.args = {{ webrtc.high_pass_filter = true webrtc.noise_suppression = false webrtc.gain_control = false webrtc.extended_filter = true webrtc.delay_agnostic = true }}
      capture.props = {{ node.name = "{name}.capture" node.passive = true {source} }}
      source.props = {{ node.name = "{name}" node.description = "{about}" priority.session = 1 priority.driver = 1 node.virtual = true }}
      sink.props = {{ node.name = "{name}.monitor" node.passive = true {sink} }}
  }} }}
]
"""


class Echo:
    def __init__(self, name: str = "vibedive-mic", source: str = "", sink: str = ""):
        self.name, self.source, self.sink = name, source, sink
        self.capture_sink = False                 # the source is the monitor of a “speaker” (only for tests)
        self.proc: subprocess.Popen | None = None

    def start(self, wait: float = 1.5) -> bool:
        conf = os.path.join(RUN, "echo.conf")
        with open(conf, "w") as f:
            f.write(CONF.format(about=tr("VibeDive: микрофон без эха", "VibeDive: microphone without echo"), name=self.name, source=(f'target.object = "{self.source}"' if self.source else "") + (" stream.capture.sink = true" if self.capture_sink else ""),
                                sink=f'target.object = "{self.sink}"' if self.sink else ""))
        try:
            self.proc = subprocess.Popen(tied(["pipewire", "-c", conf]), stdin=subprocess.DEVNULL,
                                         stdout=open(os.path.join(RUN, "echo.log"), "w"), stderr=subprocess.STDOUT)
        except OSError:
            return False
        end = time.monotonic() + wait
        while time.monotonic() < end and self.proc.poll() is None:
            out = subprocess.run(["pw-cli", "ls", "Node"], capture_output=True, text=True, timeout=2).stdout
            if f'node.name = "{self.name}"' in out:
                return True
            time.sleep(0.05)
        self.stop()
        return False

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(1.5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
