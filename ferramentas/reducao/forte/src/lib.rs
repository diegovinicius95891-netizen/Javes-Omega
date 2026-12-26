//! Redução de ruído forte: a DeepFilterNet 3, com o modelo dentro da própria DLL.
//! A interface em C que vem com ela derruba o programa inteiro quando algo falha; esta devolve o erro.
use df::tract::{DfParams, DfTract, RuntimeParams};
use ndarray::{ArrayView2, ArrayViewMut2};
use std::panic::{catch_unwind, AssertUnwindSafe};

/// Blocos de 480 amostras, um canal, 48000 por segundo, de -1 a 1. Devolve nulo se não der.
#[no_mangle]
pub extern "C" fn red_criar() -> *mut DfTract {
    catch_unwind(|| {
        // os mesmos limiares do programa oficial; com os que vêm na biblioteca ela pula partes da rede e a voz sai pior
        let ajustes = RuntimeParams::default_with_ch(1).with_thresholds(-15., 35., 35.);
        match DfTract::new(DfParams::default(), &ajustes) {
            Ok(d) if d.hop_size == 480 && d.sr == 48000 => Box::into_raw(Box::new(d)),
            _ => std::ptr::null_mut(),
        }
    })
    .unwrap_or(std::ptr::null_mut())
}

/// # Safety
/// `d` vem de red_criar; `entra` e `sai` têm 480 amostras cada.
#[no_mangle]
pub unsafe extern "C" fn red_passo(d: *mut DfTract, entra: *const f32, sai: *mut f32) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        let e = ArrayView2::from_shape_ptr((1, 480), entra);
        let s = ArrayViewMut2::from_shape_ptr((1, 480), sai);
        (*d).process(e, s).is_ok() as i32
    }))
    .unwrap_or(0)
}

/// # Safety
/// `d` vem de red_criar e não pode ser usado depois.
#[no_mangle]
pub unsafe extern "C" fn red_soltar(d: *mut DfTract) {
    let _ = catch_unwind(AssertUnwindSafe(|| drop(Box::from_raw(d))));
}
