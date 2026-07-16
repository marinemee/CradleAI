"""Audio analysis service - detect crying using Whisper"""
from pathlib import Path
from typing import List
from app.models.schemas import EventDetection


class AudioAnalyzer:
    """Handles audio analysis for crying detection"""
    
    def __init__(self, openai_api_key: str = ""):
        self.openai_api_key = openai_api_key
    
    def extract_audio(self, video_path: str) -> str:
        """Extract audio track from video"""
        import subprocess
        
        audio_path = str(Path(video_path).with_suffix(".wav"))
        
        cmd = [
            "ffmpeg", "-i", video_path,
            "-q:a", "9", "-n",
            audio_path
        ]
        
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=300)
            return audio_path
        except Exception as e:
            print(f"Error extracting audio: {e}")
            return ""
    
    def detect_crying(self, audio_path: str) -> List[EventDetection]:
        """
        Detect crying episodes in audio using Whisper + heuristics
        For MVP: placeholder that returns mock data
        """
        # TODO: Integrate OpenAI Whisper API
        # For now, return empty list (will be filled by GPT-5.6 vision + audio combined)
        return []
    
    def get_audio_features(self, audio_path: str) -> dict:
        """
        Extract audio features (pitch, energy, frequency)
        using librosa
        """
        try:
            import librosa
            y, sr = librosa.load(audio_path, sr=None)
            
            # Extract features
            mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
            energy = librosa.feature.rms(y=y)
            spectral_centroid = librosa.feature.spectral_centroid(y=y, sr=sr)
            
            return {
                "mfcc": mfcc.mean(axis=1).tolist(),
                "energy": float(energy.mean()),
                "spectral_centroid": float(spectral_centroid.mean())
            }
        except ImportError:
            return {}
        except Exception as e:
            print(f"Error extracting audio features: {e}")
            return {}
