import React from "react";
import { Calendar, Brain, Users } from "lucide-react";

interface AuthLayoutProps {
  children: React.ReactNode;
}

export const AuthLayout: React.FC<AuthLayoutProps> = ({ children }) => {
  return (
    <div className="min-h-screen bg-[#f5f6fa]">
      <div className="grid lg:grid-cols-2 min-h-screen">
        {/* Left Branding Panel */}
        <div className="hidden lg:flex bg-gradient-to-br from-blue-600 via-indigo-600 to-purple-600 text-white px-14 py-12 flex flex-col justify-start">
          <div className="mb-14">
            <h1 className="text-4xl font-extrabold tracking-tight">
              MeetOS
            </h1>
            <p className="text-sm font-semibold text-blue-100 tracking-widest uppercase mt-1">
              AI INTELLIGENCE
            </p>
          </div>

          <div className="mb-14">
            <h2 className="text-[52px] leading-[54px] font-bold">
              Welcome back!
              <span className="ml-2">👋</span>
            </h2>
            <p className="text-xl text-blue-100 max-w-md mt-4">
              Log in to your MeetPilot AI Workspace and stay productive.
            </p>
          </div>

          <div className="space-y-6">
            <div className="flex items-center gap-5">
              <div className="w-14 h-14 rounded-2xl bg-white/15 backdrop-blur flex items-center justify-center">
                <Calendar className="w-7 h-7" />
              </div>
              <div>
                <p className="text-lg font-semibold">Smart Scheduling</p>
                <p className="text-blue-100">Plan meetings effortlessly</p>
              </div>
            </div>

            <div className="flex items-center gap-5">
              <div className="w-14 h-14 rounded-2xl bg-white/15 backdrop-blur flex items-center justify-center">
                <Brain className="w-7 h-7" />
              </div>
              <div>
                <p className="text-lg font-semibold">AI-Powered Insights</p>
                <p className="text-blue-100">Get actionable insights instantly</p>
              </div>
            </div>

            <div className="flex items-center gap-5">
              <div className="w-14 h-14 rounded-2xl bg-white/15 backdrop-blur flex items-center justify-center">
                <Users className="w-7 h-7" />
              </div>
              <div>
                <p className="text-lg font-semibold">Team Productivity</p>
                <p className="text-blue-100">Collaborate and achieve more</p>
              </div>
            </div>
          </div>
        </div>

        {/* Right Panel with Card */}
        <div className="bg-[#f4f5f8] flex items-center justify-center px-20">
          <div className="w-full max-w-[560px] bg-white rounded-[32px] shadow-[0_20px_60px_rgba(15,23,42,0.08)] p-8">
            {children}
          </div>
        </div>
      </div>
    </div>
  );
};