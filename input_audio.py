import sounddevice as sd
from scipy.io.wavfile import write
import speech_recognition as sr
import os
import numpy as np

def audio_to_text():
    fs = 44100  
    seconds = 5 
    
    # FIX 1: Force an absolute path so it always saves in the correct project folder
    temp_file = os.path.abspath("output.wav")
    
    print(f"\n🎙️ Recording for {seconds} seconds... Speak now!")
    
    try:
        # Record using sounddevice
        # Let Python automatically find the JBL headset by name
        audio_data = sd.rec(int(seconds * fs), samplerate=fs, channels=1, dtype='int16')
        sd.wait()
        
        # Diagnostic print
        print(f"Max volume detected: {np.max(audio_data)}") 
        print("Recording complete! Processing...")
        
        # Save the recording
        write(temp_file, fs, audio_data)
        
    except Exception as e:
        print(f"Microphone or saving error: {e}")
        return ""

    # FIX 2: Safety check before trying to read the file
    if not os.path.exists(temp_file):
        print(f"System Error: {temp_file} was not created. Check folder permissions.")
        return ""

    recognizer = sr.Recognizer()

    try:
        # Read the file and pass it to Google STT
        with sr.AudioFile(temp_file) as source:
            audio = recognizer.record(source)

        text = recognizer.recognize_google(audio)
        print("You said:", text)
        return text

    except sr.UnknownValueError:
        print("Could not understand audio. Check output.wav to hear what was recorded.")
        return ""

    except sr.RequestError as e:
        print(f"Google STT error: {e}")
        return ""
        
    except Exception as e:
        # FIX 3: Catch any other weird file errors so it doesn't break the WebSocket connection
        print(f"Unexpected error processing audio: {e}")
        return ""