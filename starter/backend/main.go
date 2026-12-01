package main

import (
	"context"
	"io"
	"log/slog"
	"os"
	"os/signal"
	"strings"
	"syscall"

	"github.com/opensoha/soha/contracts/plugins/storagedriver"
	"github.com/opensoha/soha/contracts/plugins/storagedriver/sdk"
)

// The release build fills both values from the root manifest.
var pluginID, version string

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	opts := sdk.ServerOptions{PluginID: pluginID, Version: version}
	err := sdk.Serve(ctx, os.Stdin, opts, demoDriver{})
	stop()
	if err != nil {
		slog.Error("storage driver stopped before completing service")
		os.Exit(1)
	}
}

// The starter exposes one immutable object through the driver protocol.
type demoDriver struct{}

var _ storagedriver.Driver = demoDriver{}

const (
	demoContainer = "demo"
	demoKey       = "hello.txt"
	demoContent   = "Hello from the Soha storage driver starter.\n"
	demoETag      = `"soha-starter-1"`
)

func (demoDriver) TestConnection(context.Context, storagedriver.Binding) error {
	// The contract requires read and write access for a successful connection test.
	return storagedriver.RPCError{Code: storagedriver.CodeAccessDenied}
}

func (demoDriver) PutObject(
	context.Context, storagedriver.PutObjectRequest, io.Reader,
) (storagedriver.PutObjectResult, error) {
	return storagedriver.PutObjectResult{}, storagedriver.RPCError{Code: storagedriver.CodeAccessDenied}
}

func (demoDriver) OpenObject(
	_ context.Context, req storagedriver.OpenObjectRequest,
) (storagedriver.OpenObjectResult, error) {
	if req.Binding.Container != demoContainer || req.Binding.Prefix != "" || req.Key != demoKey {
		return storagedriver.OpenObjectResult{}, storagedriver.RPCError{Code: storagedriver.CodeNotFound}
	}
	if storagedriver.MatchesIfNoneMatch(req.IfNoneMatch, demoETag) {
		return storagedriver.OpenObjectResult{ETag: demoETag, NotModified: true}, nil
	}
	selected, err := storagedriver.ResolveByteRange(req.Range, int64(len(demoContent)))
	if err != nil {
		return storagedriver.OpenObjectResult{}, err
	}
	content := demoContent
	if selected != nil {
		content = content[selected.Start : selected.End+1]
	}
	return storagedriver.OpenObjectResult{
		ETag:          demoETag,
		ContentType:   "text/plain; charset=utf-8",
		ContentLength: int64(len(content)),
		ContentRange:  selected,
		Body:          io.NopCloser(strings.NewReader(content)),
	}, nil
}

func (demoDriver) DeleteKeys(context.Context, storagedriver.DeleteKeysRequest) error {
	return storagedriver.RPCError{Code: storagedriver.CodeAccessDenied}
}

func (demoDriver) ListPrefix(
	_ context.Context, req storagedriver.ListPrefixRequest,
) (storagedriver.ListPrefixResult, error) {
	if req.Cursor != "" {
		return storagedriver.ListPrefixResult{}, storagedriver.RPCError{Code: storagedriver.CodeInvalidCursor}
	}
	keys := []string{}
	if req.Binding.Container == demoContainer && req.Binding.Prefix == "" && strings.HasPrefix(demoKey, req.Prefix) {
		keys = append(keys, demoKey)
	}
	return storagedriver.ListPrefixResult{Keys: keys}, nil
}
