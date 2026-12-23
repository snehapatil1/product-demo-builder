"""Read-only Dashboard summaries, Setup handoff and bundled tutorial."""
import streamlit as st
from pathlib import Path
from html import escape
from base64 import b64encode

from core import storage

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "dashboard"


def request_setup(state, target):
    """Use Setup's own confirmation rather than replacing a live draft."""
    draft = state.get("setup_draft")
    state.pop("setup_pending_switch", None)
    state.pop("setup_requested_selection", None)
    if draft is None:
        state["setup_requested_selection"] = {"project_id": target}
    elif target is None or draft["project_id"] != target:
        state["setup_pending_switch"] = {"project_id": target}


def project_status(pid):
    """Describe evidence on disk; file presence is not build verification."""
    folder = storage.project_path(pid)
    try:
        if any(p.is_file() and p.stat().st_size for p in (folder / "output").glob("*.mp4")):
            return "Video file present"
        script = storage.read_script(pid, None)
        if script is not None:
            segments = script.get("segments") if isinstance(script, dict) else None
            if not isinstance(segments, list) or not segments or not all(isinstance(s, dict) for s in segments):
                return "Script status unknown"
            if all(s.get("approved") is True for s in segments):
                return "Script approved"
            return "Script in review"
        if (folder / "project.json").is_file():
            return "Setup on file"
        return "Project folder only"
    except (OSError, ValueError, AttributeError):
        return "Status unavailable"


def render_projects_table(rows):
    """Send row clicks through the Streamlit session, preserving live Setup drafts."""
    table = st.components.v2.component(
        "dashboard_projects_table", css=(_ASSETS / "table.css").read_text(encoding="utf-8"),
        js="""export default function({parentElement, data, setTriggerValue}) {
            parentElement.innerHTML = data;
            parentElement.querySelectorAll('button').forEach(button => {
                button.onclick = () => setTriggerValue('opened', button.dataset.project);
            });
        }""",
    )
    body = []
    for pid, name, date, status in rows:
        body.append(f'<tr><th scope="row"><b>{escape(name)}</b><small>{escape(pid)}</small></th>'
                    f'<td>{escape(date)}</td><td><span>{escape(status)}</span></td>'
                    f'<td><button type="button" data-project="{escape(pid, quote=True)}">Open</button></td></tr>')
    markup = ('<div class="scroll"><table aria-label="Your projects"><thead><tr>'
              + ''.join(f'<th scope="col">{col}</th>' for col in ('Project', 'Created', 'Status', 'Action'))
              + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>')
    return table(key="dashboard_table", data=markup, on_opened_change=lambda: None).opened


def render_walkthrough():
    """Interactive guide using screenshots of the real app with QA data."""
    images = {name: 'data:image/webp;base64,' + b64encode((_ASSETS / f'guide-{name}.webp').read_bytes()).decode('ascii') for name in ('setup', 'review', 'output')}
    component = st.components.v2.component(
        'demopro_walkthrough',
        css='''
.guide{aspect-ratio:16/9;position:relative;overflow:hidden;background:#eef5ff;color:#102641;font-family:Segoe UI,Arial,sans-serif}
.scene{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top;opacity:0;transition:opacity 350ms ease-in-out}.scene.active{opacity:.27}
.copy{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:flex-end;padding:4%;background:linear-gradient(transparent 0%,#fff 62%)}
.label{font-size:clamp(11px,1.3vw,15px);font-weight:750;color:#1267ed}.desc{font-size:clamp(11px,1.15vw,14px);line-height:1.35;margin:5px 0 8px;min-height:2.7em}
.progress{height:4px;background:#dce7f4;border-radius:4px;margin:0 0 9px}.progress-fill{height:100%;width:25%;background:#58c765;border-radius:4px;transition:width 350ms ease-in-out}
.actions{display:flex;gap:6px;flex-wrap:wrap}.actions button{font:600 12px Segoe UI,Arial,sans-serif;padding:6px 10px;border:1px solid #bed1e6;border-radius:6px;background:white;color:#0b2a4d;cursor:pointer}.actions button.primary{background:#1267ed;color:white;border-color:#1267ed}.actions button:disabled{opacity:.45;cursor:default}.actions button:focus-visible{outline:3px solid #58a6ff;outline-offset:2px}
@media(prefers-reduced-motion:reduce){.scene,.progress-fill{transition:none}}
''',
        js='''export default function({parentElement, data, setTriggerValue}) {
          let index=0;
          const stages=[
            ['Setup','Create a project, enter its URL, define click steps, add documentation and save.','setup'],
            ['Record & Script','On Review, record interactions and generate narration from the captured workflow.','review'],
            ['Review & Build','Edit and approve narration beside its screenshot, then build the video.','review'],
            ['Output & History','Preview the video, download available exports and manage saved versions.','output']];
          const mount=document.createElement('div'); parentElement.appendChild(mount);
          mount.innerHTML=`<div class="guide"><img class="scene active" alt=""><img class="scene" alt=""><div class="copy"><div class="label" aria-live="polite"></div><div class="desc"></div><div class="progress" aria-hidden="true"><div class="progress-fill"></div></div><div class="actions"><button data-act="prev">Previous</button><button data-act="next" class="primary">Next</button><button data-act="replay">Replay</button><button data-act="close">Close walkthrough</button></div></div></div>`;
          const scene=parentElement.querySelectorAll('.scene'), label=parentElement.querySelector('.label'), desc=parentElement.querySelector('.desc');
          const prev=parentElement.querySelector('[data-act=prev]'), next=parentElement.querySelector('[data-act=next]');
          let active=0, busy=false, lastDirection=0, timer;
          scene[0].src=data[stages[0][2]];
          function setStep(target, animate=true){
            const direction=Math.sign(target-index);
            if((busy && direction===lastDirection) || target<0 || target>=stages.length || target===index && animate)return;
            const [title, text, image]=stages[target];
            label.textContent=`${target+1} of 4 · ${title}`; desc.textContent=text;
            prev.disabled=target===0; next.disabled=target===stages.length-1;
            parentElement.querySelector('.progress-fill').style.width=`${(target+1)*25}%`;
            if(animate){
              const incoming=1-active; scene[incoming].src=data[image];
              scene[incoming].classList.add('active'); scene[active].classList.remove('active'); active=incoming;
              if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches){busy=true;lastDirection=direction;clearTimeout(timer);timer=setTimeout(()=>{busy=false},350)}
            }
            index=target;
          }
          prev.onclick=()=>setStep(index-1); next.onclick=()=>setStep(index+1);
          parentElement.querySelector('[data-act=replay]').onclick=()=>{busy=false;setStep(0)};
          parentElement.querySelector('[data-act=close]').onclick=()=>setTriggerValue('close',true);
          setStep(0,false);
          return () => mount.remove();
        }''',
    )
    def close():
        st.session_state.dashboard_walkthrough = False
    component(key='dashboard_guided_walkthrough', data=images, on_close_change=close)


def render_preview():
    with st.container(key="dashboard_player"):
        if st.session_state.get("dashboard_walkthrough", False):
            render_walkthrough()
        else:
            for key, name in (("animated", "tutorial.gif"), ("still", "tutorial-still.png")):
                with st.container(key=f"dashboard_preview_{key}"):
                    st.image(_ASSETS / name, width="stretch", output_format="PNG" if key == "still" else "auto")
        with st.container(key="dashboard_player_footer"):
            st.markdown("Guided walkthrough · screenshots use QA data" if st.session_state.get("dashboard_walkthrough", False) else "Illustrated preview · Setup → Record → Review → Output")
