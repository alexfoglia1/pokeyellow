sox -n -r 22050 -c 1 -b 8 -e unsigned-integer s_raw.wav   synth 1 whitenoise   highpass 2000 lowpass 6000   compand 0.01,0.05 -60,-60,-20,-6 -6 -90 0.5
