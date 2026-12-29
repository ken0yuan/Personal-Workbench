// Win32 WebView2 adapter. Only the bundled static UI can talk to the desktop.
// No HTTP listener, script evaluation interface or remotely navigable surface.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <wrl.h>
#include <string>
#include <memory>
#include <WebView2.h>
#ifdef GP_QA
#include <shlwapi.h>
#endif
using Microsoft::WRL::Callback;
using Microsoft::WRL::ComPtr;

using Notify = void (__stdcall *)(int, LPCWSTR);
// The local origin owns the saved AI preference, including for pre-rename installations.
constexpr wchar_t Host[] = L"gitpulse.invalid";
constexpr wchar_t Home[] = L"https://gitpulse.invalid/index.html";
#define EXPORT extern "C" __declspec(dllexport)
#define CHECK(expr) do { HRESULT h_ = (expr); if (FAILED(h_)) return h_; } while(0)
struct Text {
    LPWSTR value = nullptr;
    bool home() const { return value && wcscmp(value, Home)==0; }
    ~Text(){ CoTaskMemFree(value); }
};
struct View : public std::enable_shared_from_this<View> {
    HWND hwnd;
    std::wstring assets;
    Notify notify;
    bool shown=true;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> web;
    View(HWND h, LPCWSTR path, Notify n):hwnd(h),assets(path),notify(n){}
    ~View(){ notify=nullptr; if(controller) controller->Close(); }
    void fail(HRESULT hr){
        if(!notify) return;
        wchar_t reason[32]={};
        swprintf_s(reason,L"%08lX",static_cast<unsigned long>(hr));
        notify(1,reason);
    }
    bool home(){
        Text doc;
        return web && SUCCEEDED(web->get_Source(&doc.value)) && doc.home();
    }
    void layout(){
        if(!controller) return;
        RECT r={};
        if(GetClientRect(hwnd,&r)){
            controller->put_Bounds(r);
            controller->put_IsVisible(shown && !IsRectEmpty(&r));
            controller->NotifyParentWindowPositionChanged();
        }
    }
    HRESULT init(ICoreWebView2Controller *c){
        controller=c;
        CHECK(c->get_CoreWebView2(&web));
        ComPtr<ICoreWebView2Settings> prefs;
        CHECK(web->get_Settings(&prefs));
        CHECK(prefs->put_AreHostObjectsAllowed(FALSE));
        CHECK(prefs->put_IsWebMessageEnabled(TRUE));
        CHECK(prefs->put_AreDefaultScriptDialogsEnabled(FALSE));
        CHECK(prefs->put_AreDefaultContextMenusEnabled(FALSE));
        CHECK(prefs->put_AreDevToolsEnabled(FALSE));
        CHECK(prefs->put_IsStatusBarEnabled(FALSE));
        CHECK(prefs->put_IsZoomControlEnabled(FALSE));
        ComPtr<ICoreWebView2Settings3> keys;
        if(SUCCEEDED(prefs.As(&keys))) keys->put_AreBrowserAcceleratorKeysEnabled(FALSE);
        ComPtr<ICoreWebView2Settings4> forms;
        if(SUCCEEDED(prefs.As(&forms))){
            forms->put_IsGeneralAutofillEnabled(FALSE);
            forms->put_IsPasswordAutosaveEnabled(FALSE);
        }
        ComPtr<ICoreWebView2Controller4> drop;
        if(SUCCEEDED(controller.As(&drop))) drop->put_AllowExternalDrop(FALSE);
        ComPtr<ICoreWebView2_3> mapping;
        CHECK(web.As(&mapping));
        CHECK(mapping->SetVirtualHostNameToFolderMapping(Host,assets.c_str(),COREWEBVIEW2_HOST_RESOURCE_ACCESS_KIND_DENY));
        EventRegistrationToken token={};
        auto weak=weak_from_this();
        CHECK(web->add_NavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
            [](ICoreWebView2*,ICoreWebView2NavigationStartingEventArgs *a)->HRESULT {
                Text target;
                if(FAILED(a->get_Uri(&target.value)) || !target.home()) return a->put_Cancel(TRUE);
                return S_OK;
            }).Get(),&token));
        CHECK(web->add_FrameNavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
            [](ICoreWebView2*,ICoreWebView2NavigationStartingEventArgs *a)->HRESULT {
                return a->put_Cancel(TRUE);
            }).Get(),&token));
        CHECK(web->add_NewWindowRequested(Callback<ICoreWebView2NewWindowRequestedEventHandler>(
            [](ICoreWebView2*,ICoreWebView2NewWindowRequestedEventArgs *a)->HRESULT {
                return a->put_Handled(TRUE);
            }).Get(),&token));
        CHECK(web->add_PermissionRequested(Callback<ICoreWebView2PermissionRequestedEventHandler>(
            [](ICoreWebView2*,ICoreWebView2PermissionRequestedEventArgs *a)->HRESULT {
                return a->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY);
            }).Get(),&token));
        ComPtr<ICoreWebView2_4> downloads;
        if(SUCCEEDED(web.As(&downloads))){
            CHECK(downloads->add_DownloadStarting(Callback<ICoreWebView2DownloadStartingEventHandler>(
                [](ICoreWebView2*,ICoreWebView2DownloadStartingEventArgs *a)->HRESULT{
                    return a->put_Cancel(TRUE);
                }).Get(),&token));
        }
        CHECK(web->add_WebMessageReceived(Callback<ICoreWebView2WebMessageReceivedEventHandler>(
            [weak](ICoreWebView2*,ICoreWebView2WebMessageReceivedEventArgs *a)->HRESULT {
                auto v=weak.lock();
                Text source,msg;
                if(v && v->home() && SUCCEEDED(a->get_Source(&source.value)) && source.home()
                   && SUCCEEDED(a->TryGetWebMessageAsString(&msg.value)) && msg.value && wcslen(msg.value)<=65536)
                    v->notify(0,msg.value);
                return S_OK;
            }).Get(),&token));
        CHECK(web->add_ProcessFailed(Callback<ICoreWebView2ProcessFailedEventHandler>(
            [weak](ICoreWebView2*,ICoreWebView2ProcessFailedEventArgs *a)->HRESULT {
                COREWEBVIEW2_PROCESS_FAILED_KIND kind;
                if(SUCCEEDED(a->get_ProcessFailedKind(&kind)) && (
                    kind==COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED ||
                    kind==COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED))
                    if(auto v=weak.lock()) v->fail(E_ABORT);
                return S_OK;
            }).Get(),&token));
        layout();
        return web->Navigate(Home);
    }
    HRESULT open(LPCWSTR profile){
        auto weak=weak_from_this();
        return CreateCoreWebView2EnvironmentWithOptions(nullptr,profile,nullptr,
            Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [weak](HRESULT hr,ICoreWebView2Environment* env)->HRESULT {
                auto v=weak.lock();
                if(!v) return S_OK;
                if(FAILED(hr)||!env){ v->fail(hr); return S_OK; }
                hr=env->CreateCoreWebView2Controller(v->hwnd,
                    Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
                    [weak](HRESULT res,ICoreWebView2Controller *c)->HRESULT {
                        auto self=weak.lock();
                        if(!self){ if(c)c->Close(); return S_OK; }
                        if(SUCCEEDED(res)&&c) res=self->init(c);
                        if(FAILED(res)||!c) self->fail(res);
                        return S_OK;
                    }).Get());
                if(FAILED(hr))v->fail(hr);
                return S_OK;
            }).Get());
    }
};
using Handle=std::shared_ptr<View>;
EXPORT HRESULT gp_open(HWND window,LPCWSTR assets,LPCWSTR profile,Notify cb,Handle** result) {
    if(!window||!assets||!profile||!cb||!result)return E_INVALIDARG;
    auto v=std::make_shared<View>(window,assets,cb);
    CHECK(v->open(profile));
    *result=new Handle(std::move(v));
    return S_OK;
}
EXPORT void gp_resize(Handle* h,int show){ if(h){(*h)->shown=show!=0;(*h)->layout();} }
EXPORT void gp_focus(Handle* h){ if(h&&(*h)->controller)(*h)->controller->MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC); }
EXPORT HRESULT gp_send(Handle* h,LPCWSTR json){
    if(!h||!(*h)->home()||!json)return E_ACCESSDENIED;
    return (*h)->web->PostWebMessageAsJson(json);
}
EXPORT void gp_close(Handle* h){ delete h; }

#ifdef GP_QA
// Compiled exclusively in the private QA adapter, never in the installed DLL.
EXPORT HRESULT test_script(Handle *h,LPCWSTR js,Notify cb){
    if(!h||!(*h)->web)return E_PENDING;
    return (*h)->web->ExecuteScript(js,Callback<ICoreWebView2ExecuteScriptCompletedHandler>(
        [cb](HRESULT hr,LPCWSTR result)->HRESULT{cb(hr,result?result:L"null");return S_OK;}).Get());
}
EXPORT HRESULT test_capture(Handle *h,LPCWSTR dest,Notify cb){
    if(!h||!(*h)->web)return E_PENDING;
    ComPtr<IStream> stream;
    CHECK(SHCreateStreamOnFileEx(dest,STGM_CREATE|STGM_WRITE|STGM_SHARE_EXCLUSIVE,FILE_ATTRIBUTE_NORMAL,TRUE,nullptr,&stream));
    return (*h)->web->CapturePreview(COREWEBVIEW2_CAPTURE_PREVIEW_IMAGE_FORMAT_PNG,stream.Get(),
        Callback<ICoreWebView2CapturePreviewCompletedHandler>([cb,stream](HRESULT hr)->HRESULT{
            stream->Commit(STGC_DEFAULT);cb(hr,L"null"); return S_OK;
        }).Get());
}
#endif
