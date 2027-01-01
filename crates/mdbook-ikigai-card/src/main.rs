//! `mdbook-ikigai-card`: mdBook's preprocessor protocol around the library's `run`.
#![forbid(unsafe_code)]

use std::io::{Read, Write};
use std::process::ExitCode;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("supports") {
        let renderer = args.get(1).map(String::as_str).unwrap_or("");
        return if mdbook_ikigai_card::supports(renderer) {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }
    let mut input = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut input) {
        eprintln!("mdbook-ikigai-card: mdBook's input could not be read: {e}.");
        return ExitCode::FAILURE;
    }
    match mdbook_ikigai_card::run(&input) {
        Ok(out) => match std::io::stdout().write_all(out.as_bytes()) {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("mdbook-ikigai-card: the book could not be written: {e}.");
                ExitCode::FAILURE
            }
        },
        Err(message) => {
            eprintln!("mdbook-ikigai-card: {message}");
            ExitCode::FAILURE
        }
    }
}
