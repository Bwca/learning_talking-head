//! A puppet in a canvas, for the page: load an Inochi2D file, set parameters, draw a frame.
//!
//! The page owns the animation loop and decides the parameter values (mouth from the speech
//! cues, blinks, breathing); this only hands them to Inox2D and renders with WebGL2.

use std::collections::HashMap;

use glam::Vec2;
use inox2d::formats::inp::parse_inp;
use inox2d::puppet::Puppet;
use inox2d::render::InoxRendererExt;
use inox2d_opengl::OpenglRenderer;
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use web_sys::{HtmlCanvasElement, WebGl2RenderingContext};

#[wasm_bindgen]
pub struct PuppetView {
	puppet: Puppet,
	renderer: OpenglRenderer,
	/// Inox2D resets every parameter to its default at the start of a frame, so the
	/// page's values are kept here and applied again each frame.
	values: HashMap<String, Vec2>,
}

#[wasm_bindgen]
impl PuppetView {
	/// Parse an .inp/.inx file and set up WebGL2 rendering in `canvas`.
	#[wasm_bindgen(constructor)]
	pub fn new(canvas: HtmlCanvasElement, bytes: &[u8]) -> Result<PuppetView, JsError> {
		console_error_panic_hook::set_once();
		// Inochi2D masks need a stencil buffer
		let options = js_sys::Object::new();
		js_sys::Reflect::set(&options, &"stencil".into(), &true.into()).map_err(|_| JsError::new("options"))?;
		js_sys::Reflect::set(&options, &"premultipliedAlpha".into(), &false.into()).map_err(|_| JsError::new("options"))?;
		let ctx = canvas
			.get_context_with_context_options("webgl2", &options)
			.map_err(|_| JsError::new("getContext failed"))?
			.ok_or_else(|| JsError::new("WebGL2 is not available"))?
			.dyn_into::<WebGl2RenderingContext>()
			.map_err(|_| JsError::new("not a WebGL2 context"))?;
		let gl = glow::Context::from_webgl2_context(ctx);

		let mut model = parse_inp(bytes).map_err(|e| JsError::new(&format!("can't read the puppet: {e}")))?;
		model.puppet.init_transforms();
		model.puppet.init_rendering();
		model.puppet.init_params();
		model.puppet.init_physics();
		let mut renderer = OpenglRenderer::new(gl, &model).map_err(|e| JsError::new(&format!("renderer: {e}")))?;
		renderer.resize(canvas.width(), canvas.height());
		Ok(PuppetView { puppet: model.puppet, renderer, values: HashMap::new() })
	}

	/// Set a parameter for the next frame. Returns false if the puppet has no such parameter.
	pub fn set_param(&mut self, name: &str, x: f32, y: f32) -> bool {
		let known = match self.puppet.param_ctx.as_mut() {
			Some(ctx) => ctx.set(name, Vec2::new(x, y)).is_ok(),
			None => false,
		};
		if known {
			self.values.insert(name.to_owned(), Vec2::new(x, y));
		}
		known
	}

	/// Where the camera looks (puppet units) and how much it zooms.
	pub fn set_camera(&mut self, x: f32, y: f32, scale: f32) {
		self.renderer.camera.position = Vec2::new(x, y);
		self.renderer.camera.scale = Vec2::splat(scale);
	}

	pub fn resize(&mut self, width: u32, height: u32) {
		self.renderer.resize(width, height);
	}

	/// Apply the parameters set since the last frame, step physics by `dt` seconds, and draw.
	/// Parameters are kept between frames until set again.
	pub fn frame(&mut self, dt: f32) {
		// Inox2D's physics panics on a negative step ("time travel"), and a long pause
		// (a background tab) would fling the hair; keep the step sane.
		let dt = if dt.is_finite() { dt.clamp(0.0, 0.1) } else { 0.0 };
		self.renderer.clear();
		self.puppet.begin_frame();
		if let Some(ctx) = self.puppet.param_ctx.as_mut() {
			for (name, value) in &self.values {
				let _ = ctx.set(name, *value);
			}
		}
		self.puppet.end_frame(dt);
		self.renderer.on_begin_draw(&self.puppet);
		self.renderer.draw(&self.puppet);
		self.renderer.on_end_draw(&self.puppet);
	}
}
