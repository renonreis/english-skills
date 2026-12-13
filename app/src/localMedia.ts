// A microphone manager that works fully offline.
//
// SmallWebRTCTransport's default media manager is built on Daily's call
// object, which downloads a script from c.dailywebrtc.net at runtime. That
// breaks the offline promise of spec 0001 and the CSP blocks it, so the
// connection never starts. This one only calls getUserMedia, with echo
// cancellation, noise suppression and gain control on (spec 0001, AC-6).
// The bot's voice arrives as a remote WebRTC track and is played by
// PipecatClientAudio, so there is no player here.
//
// It also measures the two voice levels the wave follows (spec 0003, Value
// sourcing): your microphone, on the stream it already holds (no second
// getUserMedia), and the tutor, on the bot's remote track the window hands
// it. SmallWebRTCTransport only reports the bot's level through Daily's
// manager, so this one measures it itself. Neither graph plays any sound.

import { levelFromSamples } from "./live";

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
  private _audio: AudioContext | null = null;
  private _analyser: AnalyserNode | null = null;
  private _source: MediaStreamAudioSourceNode | null = null;
  private _samples = new Float32Array(1024);
  private _botTrack: MediaStreamTrack | null = null;
  private _botSource: MediaStreamAudioSourceNode | null = null;
  private _botAnalyser: AnalyserNode | null = null;
  private _botSamples = new Float32Array(1024);
  private _closed = false;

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
    if (this._closed) throw new Error("The talk was cancelled");
    if (this._stream) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
    if (this._closed) {
      for (const t of stream.getTracks()) t.stop();
      throw new Error("The talk was cancelled");
    }
    this._stream = stream;
    const track = this._stream.getAudioTracks()[0];
    track.enabled = this._micEnabled;
    console.info("Mic track settings", JSON.stringify(track.getSettings()));
    this._listen(this._stream);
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

  /**
   * Shut this manager for good. The transport goes on connecting after a disconnect that lands while the microphone
   * is still opening; failing here keeps the mic off and stops the offer from being sent.
   */
  async close() {
    this._closed = true;
    await this.disconnect();
  }

  async disconnect() {
    for (const t of this._stream?.getTracks() ?? []) t.stop();
    this._stream = null;
    this._source?.disconnect();
    this._source = null;
    this._analyser = null;
    this._botSource?.disconnect();
    this._botSource = null;
    this._botAnalyser = null;
    this._botTrack = null;
    const audio = this._audio;
    this._audio = null;
    await audio?.close().catch(() => {});
  }

  /**
   * Create and resume the level meter's AudioContext. Call it inside the
   * Start click's call chain: WKWebView starts a context suspended otherwise.
   * Reuses a live context, so a second connect never stacks two.
   */
  primeAudio() {
    if (!this._audio || this._audio.state === "closed") this._audio = new AudioContext();
    this._audio.resume().catch((e) => console.warn("Mic level meter did not start", e));
  }

  /** Your microphone level, 0 to 1 (RMS mapped from -60 dB..0 dB); 0 before the stream is up. */
  micLevel(): number {
    if (!this._analyser) return 0;
    this._analyser.getFloatTimeDomainData(this._samples);
    return levelFromSamples(this._samples);
  }

  /**
   * Meter the bot's remote audio track for botLevel(). The same track again
   * (TrackStarted fires on every unmute) does nothing; a new track, after a
   * reconnect, replaces the old one.
   */
  meterBotTrack(track: MediaStreamTrack) {
    if (track === this._botTrack) return;
    this.primeAudio();
    const audio = this._audio as AudioContext;
    this._botSource?.disconnect();
    this._botTrack = track;
    this._botAnalyser = audio.createAnalyser();
    this._botAnalyser.fftSize = this._botSamples.length;
    this._botSource = audio.createMediaStreamSource(new MediaStream([track]));
    this._botSource.connect(this._botAnalyser);
  }

  /** The tutor's voice level, 0 to 1, measured like micLevel(); 0 before its track arrives and after Stop. */
  botLevel(): number {
    if (!this._botAnalyser) return 0;
    this._botAnalyser.getFloatTimeDomainData(this._botSamples);
    return levelFromSamples(this._botSamples);
  }

  private _listen(stream: MediaStream) {
    this.primeAudio();
    const audio = this._audio as AudioContext;
    this._source?.disconnect();
    this._analyser = audio.createAnalyser();
    this._analyser.fftSize = this._samples.length;
    this._source = audio.createMediaStreamSource(stream);
    this._source.connect(this._analyser);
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
    return {
      local: { audio: this._stream?.getAudioTracks()[0] },
      bot: { audio: this._botTrack ?? undefined },
    };
  }
}
