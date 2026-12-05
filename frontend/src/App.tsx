import { useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import { Disc3, HelpCircle, LayoutDashboard, ListMusic, Library as LibIcon, ListOrdered, ListVideo, Menu, PlusCircle, Settings as Cog, Sparkles, Wand2 } from 'lucide-react'
import Dashboard from './pages/Dashboard'
import NewScan from './pages/NewScan'
import Queue from './pages/Queue'
import Sets from './pages/Sets'
import SetDetail from './pages/SetDetail'
import Tracks from './pages/Tracks'
import Unknowns from './pages/Unknowns'
import Library from './pages/Library'
import Settings from './pages/Settings'
import { PlaylistDetail, PlaylistsIndex } from './pages/Playlists'
import { DialogHost } from './components/Dialog'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/scan', label: 'New Scan', icon: PlusCircle },
  { to: '/queue', label: 'Queue', icon: ListOrdered },
  { to: '/sets', label: 'DJ Sets', icon: Disc3 },
  { to: '/tracks', label: 'All Tracks', icon: Sparkles },
  { to: '/unknowns', label: 'Unknown IDs', icon: HelpCircle },
  { to: '/playlists', label: 'Universal Playlists', icon: ListVideo },
  { to: '/collections', label: 'Smart Collections', icon: Wand2 },
  { to: '/library', label: 'Music Library', icon: LibIcon },
  { to: '/settings', label: 'Settings', icon: Cog },
]

export default function App() {
  const [open, setOpen] = useState(false)
  return (
    <BrowserRouter>
      <div className="flex h-full">
        <aside className={`fixed inset-y-0 left-0 z-40 w-56 shrink-0 border-r border-line bg-panel transition-transform md:static md:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
          <div className="flex items-center gap-2 border-b border-line px-4 py-4">
            <ListMusic className="text-acid" size={20} />
            <span className="font-black uppercase tracking-tight">DJ ID Hunter</span>
          </div>
          <nav className="p-2">
            {NAV.map(n => (
              <NavLink key={n.to} to={n.to} end={n.to === '/'} onClick={() => setOpen(false)}
                className={({ isActive }) => `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium ${isActive ? 'bg-acid text-black' : 'text-mute hover:bg-panel2 hover:text-text'}`}>
                <n.icon size={16} />{n.label}
              </NavLink>
            ))}
          </nav>
        </aside>
        {open && <div className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={() => setOpen(false)} />}
        <main className="min-w-0 flex-1 overflow-auto">
          <div className="sticky top-0 z-20 flex items-center gap-2 border-b border-line bg-ink/95 px-4 py-3 md:hidden">
            <button className="btn btn-ghost" onClick={() => setOpen(true)} aria-label="Menu"><Menu size={18} /></button>
            <span className="font-black uppercase">DJ ID Hunter</span>
          </div>
          <div className="p-4 md:p-8">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/scan" element={<NewScan />} />
              <Route path="/queue" element={<Queue />} />
              <Route path="/sets" element={<Sets />} />
              <Route path="/sets/:id" element={<SetDetail />} />
              <Route path="/tracks" element={<Tracks />} />
              <Route path="/unknowns" element={<Unknowns />} />
              <Route path="/library" element={<Library />} />
              <Route path="/playlists" element={<PlaylistsIndex />} />
              <Route path="/playlists/:id" element={<PlaylistDetail />} />
              <Route path="/collections" element={<PlaylistsIndex smart />} />
              <Route path="/collections/:id" element={<PlaylistDetail />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
            <DialogHost />
          </div>
        </main>
      </div>
    </BrowserRouter>
  )
}
