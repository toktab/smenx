import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./Layout";
import AnswerPage from "./pages/AnswerPage";
import CallPage from "./pages/CallPage";
import CallsPage from "./pages/CallsPage";
import PeoplePage from "./pages/PeoplePage";
import RecordingsPage from "./pages/RecordingsPage";
import SettingsPage from "./pages/SettingsPage";
import TranscriptPage from "./pages/TranscriptPage";

// loaded only when opened: it brings the LiveKit client with it
const TestCallPage = lazy(() => import("./pages/TestCallPage"));

/**
 * The whole site:
 *
 *   /                 Clients: everybody who called, who comes soon first (sort, filter, search)
 *   /calls            Calls: one row per phone call, the newest on top
 *   /calls/:id        One call: listen, name, reason, day, time, number ("Show everything" opens all the rest)
 *   /recordings       Recordings: upload or record something new, and the list of everything
 *   /r/:id            One recording: player + transcript editor (+ translation / check / AI answerer panels)
 *   /r/:id/answer     The AI answerer of one recording in its own tab
 *   /settings         Every setting and status in one place
 *   /test             Test call: talk to the phone agent from this browser (own page, no top bar; works on a phone)
 *
 * Code lives next to the page that uses it: src/components/<recordings|transcript|calls|settings|ui>.
 */
export default function App() {
  return (
    <Routes>
      <Route path="test" element={<Suspense fallback={null}><TestCallPage /></Suspense>} />
      <Route element={<Layout />}>
        <Route index element={<PeoplePage />} />
        <Route path="recordings" element={<RecordingsPage />} />
        <Route path="r/:id" element={<TranscriptPage />} />
        <Route path="r/:id/answer" element={<AnswerPage />} />
        <Route path="calls" element={<CallsPage />} />
        <Route path="calls/:id" element={<CallPage />} />
        <Route path="settings" element={<SettingsPage />} />
        {/* old addresses */}
        <Route path="library" element={<Navigate to="/recordings" replace />} />
        <Route path="record" element={<Navigate to="/recordings" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
