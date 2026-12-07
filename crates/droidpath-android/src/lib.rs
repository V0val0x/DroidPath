//! JNI bridge between the Android Companion app and the Rust core.
//!
//! The app loads `libdroidpath_android.so` and calls the `NativeRouter`
//! methods. Every function is defensive: JNI failures return a fallback value
//! instead of panicking across the FFI boundary.

use jni::objects::JClass;
use jni::sys::{jint, jstring};
use jni::JNIEnv;

/// Kotlin: `com.droidpath.companion.native.NativeRouter.nativeVersion()`
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeVersion(
    env: JNIEnv,
    _class: JClass,
) -> jstring {
    match env.new_string(env!("CARGO_PKG_VERSION")) {
        Ok(value) => value.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// Kotlin: `com.droidpath.companion.native.NativeRouter.nativeAdd(a, b)`
#[no_mangle]
pub extern "system" fn Java_com_droidpath_companion_native_NativeRouter_nativeAdd(
    _env: JNIEnv,
    _class: JClass,
    a: jint,
    b: jint,
) -> jint {
    a.saturating_add(b)
}

#[cfg(test)]
mod tests {
    #[test]
    fn bridge_crate_builds() {
        assert!(!env!("CARGO_PKG_VERSION").is_empty());
    }
}
