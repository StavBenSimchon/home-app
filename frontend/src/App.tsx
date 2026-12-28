// Live CD verification: no runtime behavior change.
// BuildKit cache verification: no runtime behavior change.
import { Routes, Route } from "react-router-dom";
import Dashboard from "./components/Dashboard";
import Fitness from "./components/fitness/Fitness";
import ScribdDownloader from "./components/scribd/ScribdDownloader";
import SettleUp from "./components/SettleUp";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/fitness" element={<Fitness />} />
      <Route path="/scribd" element={<ScribdDownloader />} />
      <Route path="/settle-up" element={<SettleUp />} />
    </Routes>
  );
}
