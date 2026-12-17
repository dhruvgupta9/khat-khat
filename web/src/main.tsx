import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes, useLocation, useParams } from 'react-router'
import { Languages, Waiting } from './ui'
import { OwnerScreen } from './Owner'
import { Bather, Family } from './Screens'
import { Demo } from './Demo'
import './style.css'

function App() {
  const { pathname, hash } = useLocation()
  return <Languages key={pathname + hash}>
    <Routes>
      <Route path="/" element={<OwnerScreen />} />
      <Route path="/demo" element={<Demo />} />
      <Route path="/d/:door" element={<DoorRoute />} />
      <Route path="/f/:sessionId" element={<FamilyRoute />} />
      <Route path="*" element={<Waiting error="invalid" />} />
    </Routes>
  </Languages>
}

function DoorRoute() {
  return <Bather door={useParams().door!} />
}

function FamilyRoute() {
  const { sessionId } = useParams()
  const token = useLocation().hash.slice(1)
  return token ? <Family id={sessionId!} token={token} /> : <Waiting error="invalid" />
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App /></BrowserRouter>)
