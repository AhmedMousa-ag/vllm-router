//! Routing policy: which tier a request goes to. The gateway alone decides; the
//! `model` a client sends is ignored.
//!
//!   customer data -> trusted
//!   otherwise     -> external
//!
//! Customer data = tool results in the conversation, input the guardrails flagged,
//! or a request ID already pinned to trusted. Such requests go to trusted only; if
//! trusted is down they fail, they are never re-routed to external. A bug while
//! reading the request also counts as customer data.

use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::{get_truthy, to_text};

pub const TRUSTED: &str = "trusted";
pub const EXTERNAL: &str = "external";

const REQUEST_ID_HEADER: &str = "x-request-id";
/// Set in request metadata by routing.py when the guardrails flag the input.
pub const GUARDRAIL_FLAG: &str = "guardrail_flagged";

/// Request-body keys a client could use to reach another model or endpoint
/// behind the gateway's back. Removed before the request is routed.
const FORBIDDEN_CLIENT_PARAMS: [&str; 8] = [
    "fallbacks",
    "context_window_fallbacks",
    "content_policy_fallbacks",
    "api_base",
    "base_url",
    "api_key",
    "custom_llm_provider",
    "mock_response",
];

/// Signs that a request carries customer data.
#[pyclass(frozen, get_all, eq, from_py_object)]
#[derive(Clone, Copy, PartialEq)]
pub struct Signals {
    tool_results: bool,
    guardrail_flagged: bool,
    /// An earlier call with the same request ID carried customer data.
    pinned: bool,
    /// Reading the request failed: fail closed.
    detection_failed: bool,
}

#[pymethods]
impl Signals {
    #[new]
    #[pyo3(signature = (tool_results=false, guardrail_flagged=false, pinned=false, detection_failed=false))]
    fn new(
        tool_results: bool,
        guardrail_flagged: bool,
        pinned: bool,
        detection_failed: bool,
    ) -> Self {
        Self {
            tool_results,
            guardrail_flagged,
            pinned,
            detection_failed,
        }
    }

    #[getter]
    fn customer_data(&self) -> bool {
        !self.names().is_empty()
    }

    fn names(&self) -> Vec<&'static str> {
        [
            (self.tool_results, "tool_results"),
            (self.guardrail_flagged, "guardrail_flagged"),
            (self.pinned, "pinned"),
            (self.detection_failed, "detection_failed"),
        ]
        .into_iter()
        .filter_map(|(set, name)| set.then_some(name))
        .collect()
    }
}

#[pyclass(frozen, get_all)]
pub struct Decision {
    tier: &'static str,
    reason: String,
    signals: Signals,
}

/// Value of a request header (any case), without surrounding spaces; "" if missing.
fn header(data: &Bound<'_, PyAny>, name: &str) -> PyResult<String> {
    let Some(request) = get_truthy(data, "proxy_server_request")? else {
        return Ok(String::new());
    };
    let Some(headers) = get_truthy(&request, "headers")? else {
        return Ok(String::new());
    };
    for item in headers.call_method0("items")?.try_iter()? {
        let (key, value): (Bound<'_, PyAny>, Bound<'_, PyAny>) = item?.extract()?;
        if to_text(&key)?.eq_ignore_ascii_case(name) {
            return Ok(to_text(&value)?.trim().to_owned());
        }
    }
    Ok(String::new())
}

#[pyfunction]
pub fn request_id(data: &Bound<'_, PyAny>) -> PyResult<String> {
    header(data, REQUEST_ID_HEADER)
}

#[pyfunction]
pub fn detect_signals(data: &Bound<'_, PyAny>) -> PyResult<Signals> {
    let mut tool_results = false;
    if let Some(messages) = get_truthy(data, "messages")? {
        for message in messages.try_iter()? {
            let message = message?;
            if message.is_instance_of::<PyDict>() {
                let role = message.call_method1("get", ("role",))?;
                tool_results |= role.eq("tool")?
                    || role.eq("function")?
                    || get_truthy(&message, "tool_calls")?.is_some();
            }
        }
    }
    let guardrail_flagged = match get_truthy(data, "metadata")? {
        Some(metadata) => get_truthy(&metadata, GUARDRAIL_FLAG)?.is_some(),
        None => false,
    };
    Ok(Signals {
        tool_results,
        guardrail_flagged,
        pinned: false,
        detection_failed: false,
    })
}

/// Picks the tier from the signals alone.
#[pyfunction]
pub fn decide(signals: Signals) -> Decision {
    let (tier, reason) = if signals.customer_data() {
        (
            TRUSTED,
            format!("customer_data:{}", signals.names().join("+")),
        )
    } else {
        (EXTERNAL, "no_customer_data".to_owned())
    };
    Decision {
        tier,
        reason,
        signals,
    }
}

/// Removes the forbidden parameters from the request and returns the names of those it had.
#[pyfunction]
pub fn strip_forbidden(data: &Bound<'_, PyDict>) -> PyResult<Vec<&'static str>> {
    let mut stripped = Vec::new();
    for name in FORBIDDEN_CLIENT_PARAMS {
        if let Some(value) = data.get_item(name)? {
            data.del_item(name)?;
            if !value.is_none() {
                stripped.push(name);
            }
        }
    }
    Ok(stripped)
}
