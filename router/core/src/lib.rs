//! Guardrail and routing rules of the TelcoNova gateway, as a Python module.
//!
//! Only decisions live here. Everything that touches LiteLLM (hook, auth, metrics)
//! or the network stays in the Python package `telconova`, which calls this module.

mod countries;
mod judge;
mod policy;
mod redact;
mod salary;

use pyo3::prelude::*;

/// `str(value)`. Lone surrogates, which JSON can carry and Rust strings cannot, become U+FFFD.
fn to_text(value: &Bound<'_, PyAny>) -> PyResult<String> {
    Ok(value.str()?.to_string_lossy().into_owned())
}

/// `data.get(key)`, with None and other falsy values (empty list, empty string) as None.
fn get_truthy<'py>(data: &Bound<'py, PyAny>, key: &str) -> PyResult<Option<Bound<'py, PyAny>>> {
    let value = data.call_method1("get", (key,))?;
    Ok(if value.is_truthy()? {
        Some(value)
    } else {
        None
    })
}

#[pymodule]
mod telconova_core {
    #[pymodule_export]
    use crate::judge::{judge_request, judge_score};
    #[pymodule_export]
    use crate::policy::{
        Decision, Signals, UnknownAlias, decide, detect_signals, request_id, strip_forbidden,
    };
    #[pymodule_export]
    const TRUSTED: &str = crate::policy::TRUSTED;
    #[pymodule_export]
    const EXTERNAL: &str = crate::policy::EXTERNAL;
    #[pymodule_export]
    const GUARDRAIL_FLAG: &str = crate::policy::GUARDRAIL_FLAG;
    #[pymodule_export]
    use crate::redact::{redact, redact_tree};
    #[pymodule_export]
    use crate::salary::{asks_for_salary, user_texts};
}
