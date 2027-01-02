// What a step saves by itself, without React.

/** One save at a time, `wait` ms after the last change, or at once with `flush`. `send` sends what there is then: true when it is saved. */
export class Queue {
  private timer: ReturnType<typeof setTimeout> | undefined;
  private at: Promise<boolean> | null = null;
  waiting = false; // something is not sent yet
  private send: () => Promise<boolean>;
  private wait: number;
  constructor(send: () => Promise<boolean>, wait = 1000) { this.send = send; this.wait = wait; }
  get busy() { return this.at !== null; }
  put(): void {
    this.waiting = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), this.wait);
  }
  /** True: nothing is left to save. */
  async flush(): Promise<boolean> {
    clearTimeout(this.timer);
    while (this.at) await this.at;
    if (!this.waiting) return true;
    this.waiting = false;
    this.at = this.send().finally(() => { this.at = null; });
    if (!await this.at) this.waiting = true;
    return !this.waiting;
  }
  /** When nothing is on its way. */
  async idle(): Promise<void> { while (this.at) await this.at; }
  stop(): void { clearTimeout(this.timer); }
}
