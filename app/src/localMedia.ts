// A microphone manager that works fully offline.
//
// SmallWebRTCTransport's default media manager is built on Daily's call
// object, which downloads a script from c.dailywebrtc.net at runtime. That
// breaks the offline promise of spec 0001 and the CSP blocks it, so the
// connection never starts. This one only calls getUserMedia, with echo
// cancellation, noise suppression and gain control on (spec 0001, AC-6).
// The bot's voice arrives as a remote WebRTC track and is played by
// PipecatClientAudio, so there is no player here.

type Callbacks = {
  onMicUpdated?: (mic: MediaDeviceInfo) => void;
  onAvailableMicsUpdated?: (mics: MediaDeviceInfo[]) => void;
  onTrackStarted?: (track: MediaStreamTrack, participant?: unknown) => void;
};

type ClientOptions = { callbacks?: Callbacks; enableMic?: boolean };

export const MIC_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

export class LocalMicManager {
  private _stream: MediaStream | null = null;
  private _micEnabled = true;
  private _callbacks: Callbacks = {};
  private _options: ClientOptions | null = null;
  private _selectedMic: MediaDeviceInfo | Record<string, never> = {};

  readonly supportsScreenShare = false;
  readonly mediaSupport = { mic: true, cam: false, screenShare: false };

  setUserAudioCallback(_cb: unknown) {
    // Audio goes over WebRTC, not through a PCM callback.
  }

  setClientOptions(options: ClientOptions, override = false) {
    if (this._options && !override) return;
    this._options = options;
    this._callbacks = options.callbacks ?? {};
    this._micEnabled = options.enableMic ?? true;
  }

  async initialize() {
    if (this._stream) return;
    this._stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
    const track = this._stream.getAudioTracks()[0];
    track.enabled = this._micEnabled;
    console.info("Mic track settings", JSON.stringify(track.getSettings()));
    const mics = await this.getAllMics();
    this._callbacks.onAvailableMicsUpdated?.(mics);
    const current = mics.find((m) => m.deviceId === track.getSettings().deviceId);
    if (current) {
      this._selectedMic = current;
      this._callbacks.onMicUpdated?.(current);
    }
  }

  async connect() {
    await this.initialize();
  }

  async disconnect() {
    for (const t of this._stream?.getTracks() ?? []) t.stop();
    this._stream = null;
  }

  async interruptBotAudio() {}
  bufferBotAudio() {}

  async getAllMics() {
    return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput");
  }
  async getAllCams() {
    return [] as MediaDeviceInfo[];
  }
  async getAllSpeakers() {
    return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audiooutput");
  }

  updateMic(_micId: string) {
    console.warn("Choosing a microphone is not supported yet; using the system default.");
  }
  updateCam() {}
  updateSpeaker() {}

  get selectedMic() {
    return this._selectedMic;
  }
  get selectedCam() {
    return {};
  }
  get selectedSpeaker() {
    return {};
  }

  enableMic(enable: boolean) {
    this._micEnabled = enable;
    for (const t of this._stream?.getAudioTracks() ?? []) t.enabled = enable;
  }
  enableCam() {}
  enableScreenShare() {}

  get isMicEnabled() {
    return this._micEnabled;
  }
  get isCamEnabled() {
    return false;
  }
  get isSharingScreen() {
    return false;
  }

  tracks() {
    return { local: { audio: this._stream?.getAudioTracks()[0] } };
  }
}
