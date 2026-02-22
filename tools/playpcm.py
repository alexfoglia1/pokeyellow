import numpy as np
import sounddevice as sd
import sys

data = np.fromfile(sys.argv[1], dtype=np.uint8)
audio = (data.astype(np.float32) - 128.0)/128.0

rate = 22050 / float(sys.argv[2])
print("Sample rate: {}".format(rate))
sd.play(audio, samplerate=rate)
sd.wait()
