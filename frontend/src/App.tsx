import { Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import Home from "./pages/Home";
import Library from "./pages/Library";
import Record from "./pages/Record";
import Transcript from "./pages/Transcript";
import Answer from "./pages/Answer";
import Calls from "./pages/Calls";

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Home />} />
        <Route path="record" element={<Record />} />
        <Route path="library" element={<Library />} />
        <Route path="calls" element={<Calls />} />
        <Route path="r/:id" element={<Transcript />} />
        <Route path="r/:id/answer" element={<Answer />} />
        <Route path="*" element={<Home />} />
      </Route>
    </Routes>
  );
}
