import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { updateProfile } from '../api';

const SUGGESTED_SKILLS = ['Python', 'JavaScript', 'TypeScript', 'React', 'Django', 'Testing', 'Documentation', 'Data science', 'DevOps'];

export default function Onboarding() {
  const navigate = useNavigate();
  const [step, setStep] = useState(1); const [skills, setSkills] = useState([]); const [level, setLevel] = useState(1); const [hours, setHours] = useState(3); const [interests, setInterests] = useState(''); const [error, setError] = useState('');
  const toggle = (skill) => setSkills((items) => items.includes(skill) ? items.filter((x) => x !== skill) : [...items, skill]);
  const save = async () => { try { await updateProfile({ skills, level, hours_per_week: hours, interests_text: interests }); navigate('/'); } catch (e) { setError(e.message); } };
  return <main className="onboarding"><div className="stepper" aria-label={`Step ${step} of 3`}><span className={step >= 1 ? 'active' : ''}>1</span><i /><span className={step >= 2 ? 'active' : ''}>2</span><i /><span className={step >= 3 ? 'active' : ''}>3</span></div>
    {step === 1 && <section><p className="eyebrow">STEP 1 OF 3</p><h1>What do you want to build with?</h1><p>Pick skills you know or want to practice.</p><div className="skill-chips">{SUGGESTED_SKILLS.map((skill) => <button className={skills.includes(skill) ? 'selected' : ''} onClick={() => toggle(skill)} key={skill}>{skills.includes(skill) ? '✓ ' : ''}{skill}</button>)}</div><button className="text-button" onClick={() => setError('GitHub language import will be available after you connect a GitHub account.')}>Import from GitHub languages</button></section>}
    {step === 2 && <section><p className="eyebrow">STEP 2 OF 3</p><h1>Set your pace</h1><label>Experience level: <b>{level}/5</b><input aria-label="Experience level" type="range" min="1" max="5" value={level} onChange={(e) => setLevel(Number(e.target.value))}/></label><label>Hours available per week<input aria-label="Hours per week" type="number" min="1" max="80" value={hours} onChange={(e) => setHours(Number(e.target.value))}/></label></section>}
    {step === 3 && <section><p className="eyebrow">STEP 3 OF 3</p><h1>What interests you?</h1><textarea value={interests} onChange={(e) => setInterests(e.target.value)} placeholder="For example: data visualisation, developer tools, accessibility…"/><p>You can skip this and refine your matches later.</p></section>}
    {error && <p className="form-error">{error}</p>}<div className="onboarding-actions">{step > 1 && <button className="btn btn-outline" onClick={() => setStep(step - 1)}>Back</button>}{step < 3 ? <button className="btn" onClick={() => setStep(step + 1)}>Continue</button> : <><button className="btn btn-outline" onClick={() => navigate('/')}>Skip for now</button><button className="btn" onClick={save}>Find my issues</button></>}</div>
  </main>;
}
