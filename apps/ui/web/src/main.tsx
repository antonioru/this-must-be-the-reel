import { createRoot } from "react-dom/client";
import { App } from "./App";
import { listen } from "./claude";
import "./styles.css";

document.addEventListener("touchstart", () => {}, { passive: true }); // an iPhone shows :active, what a finger presses, only where something listens for touches

// no StrictMode: it mounts twice in dev, and a <video> can be wired to the sound preview once in its life
createRoot(document.getElementById("root")!).render(<App />);
listen();
