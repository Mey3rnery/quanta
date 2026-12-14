//! The same link without a window: for a server that stays on (Docker, a computer without a screen) and for the tests.
use std::path::PathBuf;
use std::time::Duration;

use anyhow::{bail, Context, Result};
use quanta_link as link;

const HELP: &str = "quanta-link hub <porta do quanta> <pasta de dados>   torna este servidor um hub (QUANTA_APP_KEY igual à do servidor)
quanta-link achar                                     mostra os hubs da rede
quanta-link entrar <pasta> <código ou link>           entra com um código e mostra o bilhete do primeiro acesso
quanta-link abrir <pasta> <porta>                     o Quanta do hub em http://localhost:<porta>";

#[tokio::main]
async fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let a: Vec<&str> = a.iter().map(String::as_str).collect();
    match a[..] {
        ["hub", port, data] => {
            let key = std::env::var("QUANTA_APP_KEY").context("falta QUANTA_APP_KEY")?;
            link::hub(port.parse()?, key, PathBuf::from(data).join("hub.key"), |_| {}).await;
        }
        ["achar"] => {
            for h in look(5).await? {
                println!("{}  {}", h.id, h.name);
            }
        }
        ["entrar", data, code] => {
            let data = PathBuf::from(data);
            let (hub, code, outside) = link::read_invite(code);
            let (hub, away) = match hub {
                Some(h) => (h, outside),
                None => match &look(5).await?[..] {
                    [h] => (h.id.parse()?, false),
                    [] => bail!("nenhum hub encontrado na rede"),
                    _ => bail!("há mais de um hub na rede: use o link"),
                },
            };
            let (home, ticket) = link::pair(link::own_key(&data.join("aparelho.key"))?, hub, &code, "linha de comando", away).await?;
            home.save(&data.join("hub-do-laboratorio.json"))?;
            println!("{ticket}");
        }
        ["abrir", data, port] => {
            let data = PathBuf::from(data);
            let home = link::Home::load(&data.join("hub-do-laboratorio.json")).context("este computador ainda não entrou em nenhum hub")?;
            let listener = tokio::net::TcpListener::bind(("127.0.0.1", port.parse()?)).await?;
            let (mut state, _task) = link::visit(listener, link::own_key(&data.join("aparelho.key"))?, &home).await?;
            loop {
                println!("{:?}", *state.borrow_and_update());
                state.changed().await?;
            }
        }
        _ => println!("{HELP}"),
    }
    Ok(())
}

async fn look(seconds: u64) -> Result<Vec<link::Found>> {
    let s = link::Search::start(iroh::SecretKey::generate()).await?;
    tokio::time::sleep(Duration::from_secs(seconds)).await;
    let out = s.list();
    s.stop().await;
    Ok(out)
}
