use anyhow::{Context, Result, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use std::{
    collections::VecDeque,
    io::{BufRead, BufReader, Read, Write},
    net::{Ipv4Addr, TcpListener, TcpStream},
    sync::{Arc, LazyLock, Mutex},
    thread,
    time::Duration,
};
use uuid::Uuid;

type Pages = Arc<Mutex<VecDeque<(String, Arc<str>)>>>;

struct Server {
    port: u16,
    pages: Pages,
}

static SERVER: LazyLock<Mutex<Option<Server>>> = LazyLock::new(Mutex::default);

fn escape(value: &str) -> String {
    value
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

fn document(title: &str, caption: &str, svg: &str, language: &str) -> String {
    let title = escape(title);
    let caption = escape(caption);
    let svg = STANDARD.encode(svg);
    let language = if language == "en" { "en" } else { "zh-CN" };
    format!(
        r#"<!doctype html><html lang="{language}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · RailScope</title>
<style>
body{{margin:0;background:#f0f3f7;color:#172b3a;font:16px system-ui,sans-serif}}
main{{max-width:1500px;margin:auto;padding:clamp(16px,4vw,48px)}}
h1{{font-size:clamp(22px,3vw,36px);margin:0 0 .45em}}
p{{color:#495e6e;margin:0 0 1.2em;overflow-wrap:anywhere}}
figure{{margin:0;background:#fff;border:1px solid #d7dfe7;overflow:auto;border-radius:12px}}
img{{display:block;width:100%;min-width:760px;height:auto}}
@media print{{body{{background:white}}main{{padding:0}}img{{min-width:0}}figure{{border:none}}}}
</style><main><h1>{title}</h1><p>{caption}</p>
<figure><img src="data:image/svg+xml;base64,{svg}" alt="{title}"></figure></main></html>"#
    )
}

fn serve(mut stream: TcpStream, port: u16, pages: &Pages) -> std::io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_millis(750)))?;
    stream.set_write_timeout(Some(Duration::from_secs(2)))?;
    let mut lines = BufReader::new((&stream).take(8192)).lines();
    let request = lines.next().transpose()?.unwrap_or_default();
    let fields: Vec<_> = request.split_whitespace().collect();
    let mut correct_host = false;
    let mut complete = false;
    let expected_host = format!("127.0.0.1:{port}");
    for line in lines {
        let line = line?;
        if line.is_empty() {
            complete = true;
            break;
        }
        if let Some((name, value)) = line.split_once(':')
            && name.eq_ignore_ascii_case("host")
        {
            correct_host = value.trim() == expected_host;
        }
    }
    let page = match fields.as_slice() {
        ["GET", path, "HTTP/1.0" | "HTTP/1.1"] if correct_host && complete => pages
            .lock()
            .unwrap()
            .iter()
            .find(|(key, _)| key == path)
            .map(|(_, page)| Arc::clone(page)),
        _ => None,
    };
    let (status, body) = page
        .as_deref()
        .map_or(("404 Not Found", "Not Found"), |body| ("200 OK", body));
    write!(
        stream,
        "HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\n\
        Connection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n\
        Referrer-Policy: no-referrer\r\nContent-Security-Policy: default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'\r\n\r\n",
        body.len()
    )?;
    stream.write_all(body.as_bytes())
}

impl Server {
    fn start() -> Result<Self> {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?;
        let port = listener.local_addr()?.port();
        let pages = Pages::default();
        let shared = Arc::clone(&pages);
        thread::Builder::new()
            .name("railscope-presentation".into())
            .spawn(move || {
                for stream in listener.incoming().flatten() {
                    let _ = serve(stream, port, &shared);
                }
            })?;
        Ok(Self { port, pages })
    }
}

#[cfg(windows)]
fn open_browser(url: &str) -> Result<()> {
    use windows_sys::Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL};
    let wide: Vec<u16> = url.encode_utf16().chain([0]).collect();
    // The URL is assembled from the listener's port and a generated identifier.
    let result = unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            std::ptr::null(),
            wide.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            SW_SHOWNORMAL,
        )
    };
    ensure!(result as isize > 32, "无法打开默认浏览器");
    Ok(())
}

#[cfg(not(windows))]
fn open_browser(_url: &str) -> Result<()> {
    anyhow::bail!("当前平台无法自动打开浏览器")
}

fn publish(title: &str, caption: &str, svg: &str, language: &str) -> Result<String> {
    ensure!(
        !svg.is_empty()
            && svg.len() <= 6 * 1024 * 1024
            && title.len() <= 800
            && caption.len() <= 4096,
        "图面超出浏览器展示限制"
    );
    let page = document(title, caption, svg, language);
    let path = format!("/view/{}", Uuid::new_v4());
    let mut state = SERVER.lock().unwrap();
    if state.is_none() {
        *state = Some(Server::start().context("浏览器展示服务无法启动")?);
    }
    let server = state.as_ref().unwrap();
    let mut pages = server.pages.lock().unwrap();
    if pages.len() == 6 {
        pages.pop_front();
    }
    pages.push_back((path.clone(), Arc::from(page)));
    Ok(format!("http://127.0.0.1:{}{path}", server.port))
}

#[tauri::command]
pub(super) async fn publish_view(
    title: String,
    caption: String,
    svg: String,
    language: String,
) -> super::AppResult<()> {
    let url = publish(&title, &caption, &svg, &language).map_err(|error| error.to_string())?;
    open_browser(&url).map_err(|error| error.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_selected_loopback_document_is_visible() -> Result<()> {
        let url = publish("a < b", "scope", "<svg/>", "en")?;
        let (host, path) = url
            .strip_prefix("http://")
            .unwrap()
            .split_once('/')
            .unwrap();
        let request = |method: &str, target: &str, header: &str| -> Result<String> {
            let mut socket = TcpStream::connect(host)?;
            socket.set_read_timeout(Some(Duration::from_secs(3)))?;
            write!(
                socket,
                "{method} /{target} HTTP/1.1\r\nHost: {header}\r\n\r\n"
            )?;
            let mut body = String::new();
            socket.read_to_string(&mut body)?;
            Ok(body)
        };
        let page = request("GET", path, host)?;
        assert!(
            page.starts_with("HTTP/1.1 200")
                && page.contains("a &lt; b")
                && page.contains("PHN2Zy8+")
        );
        assert!(request("GET", "view/unknown", host)?.starts_with("HTTP/1.1 404"));
        assert!(request("GET", path, "wrong.example")?.starts_with("HTTP/1.1 404"));
        assert!(request("POST", path, host)?.starts_with("HTTP/1.1 404"));
        Ok(())
    }
}
