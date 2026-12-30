import { hasLiveLogin, clearLogin } from './session';
import React, { lazy, Suspense, useEffect } from "react";
import axios from "axios";
import { Routes, Route, Navigate, useLocation } from "react-router-dom";
import { DialogHost } from "./components/dialogs";


// each page downloads only when first opened
const LandingPage = lazy(() => import("./pages/landingpage"));
const Login = lazy(() => import("./pages/Login"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const ResumeAnalyzer = lazy(() => import("./pages/ResumeAnalyzer"));
const Interview = lazy(() => import("./pages/Interview"));
const CodeEditor = lazy(() => import("./pages/CodeEditor"));
const FindJobs = lazy(() => import("./pages/Find_jobs"));
const ResumeBuilder = lazy(() => import("./pages/ResumeBuilder"));
const SkillRoadmap = lazy(() => import("./pages/Roadmap"));
const ProfilePage = lazy(() => import("./pages/profile"));
const LeaderboardPage = lazy(() => import("./pages/leaderboard"));
const AboutPage = lazy(() => import("./components/About"));
const LegalPage = lazy(() => import("./components/Policy"));
const PlatformPage = lazy(() => import("./components/Platform"));
const ElevateAIChat = lazy(() => import("./pages/messages"));
const ElevateFeed = lazy(() => import("./pages/feed"));
const SkillRoadmap2 = lazy(() => import("./pages/Roadmap2"));

const ProtectedRoute = ({ children }) => {
  const user = localStorage.getItem("user") && hasLiveLogin();
  const location = useLocation();

  if (!user) {
    clearLogin();
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return children;
};


// tells the server this person is online, only while the tab is in front
const usePresence = () => {
  useEffect(() => {
    const ping = () => {
      const token = localStorage.getItem("token");
      if (!token || document.visibilityState !== "visible") return;
      axios.post(`${import.meta.env.VITE_API_BASE_URL}/presence`, {}, { headers: { Authorization: `Bearer ${token}` } })
        .catch(() => {});
    };
    ping();
    const interval = setInterval(ping, 30000);
    document.addEventListener("visibilitychange", ping);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", ping);
    };
  }, []);
};

function App() {
  usePresence();
  return (
    <>
    <DialogHost />
    <Suspense fallback={<div className="min-h-screen bg-[#050b14]" />}>
    <Routes>

      <Route path="/" element={<LandingPage />} />

      <Route path="/login" element={<Login />} />

      <Route path="/about" element={<AboutPage />} />

      <Route path="/legal" element={<LegalPage />} />

      <Route path="/platform" element={<PlatformPage />} />

      <Route path="/profile/:id" element={<ProfilePage />} />

      <Route path="/Roadmap2" element={<SkillRoadmap2 />} />


      <Route
        path="/Dashboard"
        element={
          <ProtectedRoute>
            <Dashboard />
          </ProtectedRoute>
        }
      />

      <Route
        path="/ResumeAnalyzer"
        element={
          <ProtectedRoute>
            <ResumeAnalyzer />
          </ProtectedRoute>
        }
      />

      <Route
        path="/code"
        element={
          <ProtectedRoute>
            <CodeEditor />
          </ProtectedRoute>
        }
      />

      <Route
        path="/Interview"
        element={
          <ProtectedRoute>
            <Interview />
          </ProtectedRoute>
        }
      />

      <Route
        path="/Internships"
        element={
          <ProtectedRoute>
            <FindJobs key="internships" internships />
          </ProtectedRoute>
        }
      />

       <Route
        path="/Find_jobs"
        element={
          <ProtectedRoute>
            <FindJobs />
          </ProtectedRoute>
        }
      /> 

      <Route
        path="/ResumeBuilder"
        element={
          <ProtectedRoute>
            <ResumeBuilder />
          </ProtectedRoute>
        }
      />

      <Route
        path="/Roadmap"
        element={
          <ProtectedRoute>
            <SkillRoadmap />
          </ProtectedRoute>
        }
      />

      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <ProfilePage />
          </ProtectedRoute>
        }
      />
 
      <Route
        path="/leaderboard"
        element={
          <ProtectedRoute>
            <LeaderboardPage />
          </ProtectedRoute>
        }
      /> 

      <Route
        path="/messages"
        element={
          <ProtectedRoute>
            <ElevateAIChat />
          </ProtectedRoute>
        }
      /> 
      <Route
  path="/feed"
  element={
    <ProtectedRoute>
      <ElevateFeed />
    </ProtectedRoute>
  }
/>
      <Route
  path="/chat/:receiver_id"
  element={
    <ProtectedRoute>
      <ElevateAIChat />
    </ProtectedRoute>
  }
/>
      <Route path="*" element={<Navigate to="/" replace />} />

    </Routes>
    </Suspense>
    </>
  );
}

export default App;