//! Routing policy: which tier a request may reach.
//!
//! Clients ask for an alias, never a real model:
//!   auto     -> the gateway picks: trusted if the request carries customer data, else external
//!   trusted  -> always trusted
//!   external -> external, unless the request carries customer data (then trusted)
//!
//! Customer data = the logged-in customer (x-customer-id header), tool results in
//! the conversation, or input the guardrails flagged. Such requests go to trusted
//! only; if trusted is down they fail, they are never re-routed to external.

use pyo3::create_exception;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::{get_truthy, to_text};

pub const TRUSTED: &str = "trusted";
pub const EXTERNAL: &str = "external";
const AUTO: &str = "auto";

const CUSTOMER_HEADER: &str = "x-customer-id";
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

create_exception!(telconova_core, UnknownAlias, PyValueError);

/// Signs that a request carries customer data.
#[pyclass(frozen, get_all, eq, from_py_object)]
#[derive(Clone, Copy, PartialEq)]
pub struct Signals {
    customer_context: bool,
    tool_results: bool,
    guardrail_flagged: bool,
}

#[pymethods]
impl Signals {
    #[new]
    #[pyo3(signature = (customer_context=false, tool_results=false, guardrail_flagged=false))]
    fn new(customer_context: bool, tool_results: bool, guardrail_flagged: bool) -> Self {
        Self {
            customer_context,
            tool_results,
            guardrail_flagged,
        }
    }

    #[getter]
    fn customer_data(&self) -> bool {
        self.customer_context || self.tool_results || self.guardrail_flagged
    }

    fn names(&self) -> Vec<&'static str> {
        [
            (self.customer_context, "customer_context"),
            (self.tool_results, "tool_results"),
            (self.guardrail_flagged, "guardrail_flagged"),
        ]
        .into_iter()
        .filter_map(|(set, name)| set.then_some(name))
        .collect()
    }
}

#[pyclass(frozen, get_all)]
pub struct Decision {
    requested: String,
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
        customer_context: !header(data, CUSTOMER_HEADER)?.is_empty(),
        tool_results,
        guardrail_flagged,
    })
}

/// Picks the tier. Raises UnknownAlias for anything that is not auto, trusted or external.
#[pyfunction]
pub fn decide(requested: &Bound<'_, PyAny>, signals: Signals) -> PyResult<Decision> {
    let requested = to_text(requested)?;
    let alias = requested.trim().to_lowercase();
    if ![AUTO, EXTERNAL, TRUSTED].contains(&alias.as_str()) {
        return Err(UnknownAlias::new_err(format!(
            "unknown model alias '{requested}'; use one of auto, external, trusted"
        )));
    }
    let (tier, reason) = if signals.customer_data() {
        let denied = if alias == EXTERNAL {
            "external_denied_"
        } else {
            ""
        };
        (
            TRUSTED,
            format!("{denied}customer_data:{}", signals.names().join("+")),
        )
    } else if alias == TRUSTED {
        (TRUSTED, "client_requested_trusted".to_owned())
    } else if alias == EXTERNAL {
        (EXTERNAL, "client_requested_external".to_owned())
    } else {
        (EXTERNAL, "no_customer_data".to_owned())
    };
    Ok(Decision {
        requested: alias,
        tier,
        reason,
        signals,
    })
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
