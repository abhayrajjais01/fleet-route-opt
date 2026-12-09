// ─── PRIVACY NOTICE (/privacy) ──────────────────────────────────────────────────────────────────
// What the public site and the demo do with personal data, in plain language, written to India's Digital Personal
// Data Protection Act, 2023. Every statement here must stay true of the code: if you change what the "Explore demo"
// form stores, who is emailed, how long requests are kept (DEMO_REQUEST_RETENTION_DAYS) or which outside services
// the pages load, update this page and LAST_UPDATED in the same change.
import { useEffect, type ReactNode } from 'react'
import { PitchFooter, PitchHeader } from './PitchChrome'
import './pitch.css'

const LAST_UPDATED = '9 December 2026'
const CONTACT = (import.meta.env.VITE_CONTACT_EMAIL as string | undefined)?.trim() || null
const link = 'rounded font-medium text-blue-700 underline underline-offset-2 hover:text-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600'

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return <section aria-labelledby={id} className="border-t border-slate-200 pt-8">
    <h2 id={id} className="text-xl font-semibold tracking-tight text-slate-900">{title}</h2>
    <div className="mt-3 space-y-3 text-base leading-relaxed text-slate-700">{children}</div>
  </section>
}

function List({ items }: { items: ReactNode[] }) {
  return <ul className="list-disc space-y-1.5 pl-5 marker:text-slate-400">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
}

function Contact() {
  return CONTACT
    ? <>email <a href={`mailto:${CONTACT}`} className={link}>{CONTACT}</a></>
    : <>reply to any email you have received from the FleetOps team</>
}

export default function PrivacyPage() {
  useEffect(() => {
    const original = document.title
    document.title = 'Privacy notice · FleetOps'
    return () => { document.title = original }
  }, [])

  return <div className="pitch-page min-h-screen bg-white text-slate-900">
    <PitchHeader />
    <main id="pitch-main" className="pitch-container max-w-3xl py-12 sm:py-16">
      <p className="text-sm font-semibold tracking-[0.12em] text-blue-700 uppercase">Privacy</p>
      <h1 className="pitch-heading mt-3">Privacy notice</h1>
      <p className="mt-3 text-sm text-slate-500">Last updated {LAST_UPDATED}</p>
      <p className="mt-6 text-lg leading-relaxed text-slate-700">
        This notice explains what the FleetOps website and demo do with your personal data, and the choices you have.
        In short: we only ask for what we need to reply to your demo request, we don’t sell it or share it for
        advertising, and we delete it after 12 months.
      </p>

      <div className="mt-10 space-y-10">
        <Section id="what" title="What we collect">
          <p>When you fill in the <a href="/demo" className={link}>Explore demo</a> form we store:</p>
          <List items={[
            'your name, email address and phone number',
            'your company, if you give it',
            'the parts of FleetOps you said you were interested in, if any',
            'that you agreed to be contacted, and when you sent the form',
          ]} />
          <p>We don’t store your IP address or any device or browser identifier with your request. The website has no
            advertising or analytics trackers.</p>
        </Section>

        <Section id="why" title="Why we use it">
          <p>Only to contact you about your demo: to answer your questions and to follow up on whether FleetOps could
            work for you. We don’t add you to a mailing list, we don’t sell your details, and we don’t share them with
            anyone for their own use.</p>
          <p>We use it because you agreed to this on the form. You can withdraw that agreement at any time (see “Your
            rights” below); it doesn’t affect anything we did before you withdrew it.</p>
        </Section>

        <Section id="who" title="Who can see it">
          <List items={[
            'The FleetOps team. Each new request is emailed to the team, and team administrators can see requests in the FleetOps workspace after signing in with their own accounts. The shared demo accounts cannot see them.',
            'The companies that run the service for us, only as needed to run it: our website and server hosting, our database hosting and our email delivery provider. They may keep standard server logs (such as IP address and browser type) for a short time for security.',
          ]} />
        </Section>

        <Section id="how-long" title="How long we keep it">
          <p>We delete your request automatically 12 months after you send it, or sooner if you ask us to.</p>
        </Section>

        <Section id="demo" title="Using the demo workspace">
          <List items={[
            'The demo is filled with sample orders, vehicles and drivers, shared by everyone who opens it. Please don’t enter real customer or personal information there.',
            'To keep you signed in, the demo saves a sign-in token in your browser’s session storage. It is removed when you close the tab. The driver screen also saves its delivery list on your device so it keeps working without signal.',
            'Maps are loaded from OpenStreetMap and OpenFreeMap, and the workspace loads its fonts from Google Fonts. Like any website, those services see your IP address when your browser fetches them. If you search for an address in the workspace, the text you type is sent to OpenStreetMap’s address search (Nominatim).',
          ]} />
        </Section>

        <Section id="security" title="Keeping it safe">
          <p>The site is served over HTTPS. Requests can only be read by signed-in team administrators, account
            passwords are stored only as one-way hashes, never as plain text, and sign-in attempts and form submissions are rate-limited.</p>
        </Section>

        <Section id="rights" title="Your rights">
          <p>Under India’s Digital Personal Data Protection Act, 2023 you can ask us to:</p>
          <List items={[
            'tell you what personal data we hold about you and how we have used it',
            'correct or complete it',
            'delete it',
            'stop contacting you (withdraw your consent)',
          ]} />
          <p>You can also raise a complaint with us, and name someone to exercise these rights for you if you are unable
            to. To do any of this, <Contact />. We aim to reply within 7 days. If you are not satisfied with our answer,
            you can complain to the Data Protection Board of India.</p>
        </Section>

        <Section id="children" title="Children">
          <p>FleetOps is a business product for people aged 18 and over. Please don’t send us a request on behalf of
            a child.</p>
        </Section>

        <Section id="changes" title="Changes to this notice">
          <p>If we change how we use personal data we will update this page and the date at the top. If a change
            affects requests you already sent, we will tell you by email before it applies.</p>
        </Section>
      </div>
    </main>
    <PitchFooter />
  </div>
}
