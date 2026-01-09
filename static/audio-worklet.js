class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.port.postMessage({ type: "ready" });
  }

  process(inputs) {
    const input = inputs[0];
    if (input && input[0]) {
      this.port.postMessage(input[0]);
    }
    return true;
  }
}

registerProcessor("capture-processor", CaptureProcessor);
