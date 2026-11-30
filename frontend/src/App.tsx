import { Navigate, Route, Routes } from "react-router-dom";
import { Shell } from "@/components/Shell";
import DigestsPage from "@/pages/Digests";
import FeedsPage from "@/pages/Feeds";
import FeedListPage from "@/pages/settings/Feeds";
import HomePage from "@/pages/Home";
import PapersPage from "@/pages/Papers";
import PapersGraphPage from "@/pages/PapersGraph";
import PapersTagsPage from "@/pages/PapersTags";
import SettingsPage from "@/pages/Settings";
import AboutPage from "@/pages/settings/About";
import EmailPage from "@/pages/settings/Email";
import RankingPage from "@/pages/settings/Ranking";
import GeneralPage from "@/pages/settings/General";
import HelpPage from "@/pages/settings/Help";
import InterestsPage from "@/pages/settings/Interests";
import JobsPage from "@/pages/settings/Jobs";
import LLMPage from "@/pages/settings/LLM";
import NotesFolderPage from "@/pages/settings/NotesFolder";
import ZoteroPage from "@/pages/settings/Zotero";

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<HomePage />} />
        <Route path="digests" element={<DigestsPage />} />
        <Route path="digests/across" element={<DigestsPage view="across" />} />
        <Route path="digests/:date" element={<DigestsPage view="list" />} />
        <Route path="digests/:date/map" element={<DigestsPage view="map" />} />
        <Route path="digests/:date/export" element={<DigestsPage view="export" />} />
        <Route path="feeds" element={<FeedsPage />} />
        <Route path="feeds/:date" element={<FeedsPage />} />
        <Route path="papers" element={<PapersPage />} />
        <Route path="papers/tags" element={<PapersTagsPage />} />
        <Route path="papers/graph" element={<PapersGraphPage />} />
        <Route path="papers/:stem" element={<PapersPage />} />
        <Route path="help" element={<HelpPage />} />
        <Route path="help/:section" element={<HelpPage />} />
        <Route path="settings" element={<SettingsPage />}>
          <Route index element={<Navigate to="general" replace />} />
          <Route path="general" element={<GeneralPage />} />
          <Route path="interests" element={<InterestsPage />} />
          <Route path="feeds" element={<FeedListPage />} />
          <Route path="jobs" element={<JobsPage />} />
          <Route path="zotero" element={<ZoteroPage />} />
          <Route path="llm" element={<LLMPage />} />
          <Route path="ranking" element={<RankingPage />} />
          <Route path="embeddings" element={<Navigate to="/settings/ranking" replace />} />
          <Route path="email" element={<EmailPage />} />
          <Route path="autocommit" element={<Navigate to="/settings/notes-folder" replace />} />
          <Route path="notes-folder" element={<NotesFolderPage />} />
          <Route path="obsidian" element={<Navigate to="/settings/notes-folder" replace />} />
          <Route path="help" element={<Navigate to="/help" replace />} />
          <Route path="about" element={<AboutPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
