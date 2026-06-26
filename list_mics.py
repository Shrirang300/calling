import sounddevice as sd

print("Available Audio Devices:\n")
print(sd.query_devices())
print("\nLook for your actual microphone in the list above.")
print("Note the number on the far left of its name.")