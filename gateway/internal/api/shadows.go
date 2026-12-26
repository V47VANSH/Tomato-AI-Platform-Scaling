package api

import (
	"context"
	"log/slog"
	"sync"

	"tomato-ai-platform/gateway/internal/pipeline"
)

// shadows are copies of live requests that run after their callers have gone (docs/decisions/0069).
type shadows struct {
	running sync.WaitGroup
	ctx     context.Context // they belong to the server and not to a request
	stop    context.CancelFunc
}

func newShadows() *shadows {
	ctx, stop := context.WithCancel(context.Background())
	return &shadows{ctx: ctx, stop: stop}
}

// copyLater sends a copy to the shadow of the route, if it has one. It takes one of the places that evaluations use. If none is
// free there is no copy: live requests go first.
func (server *Server) copyLater(question pipeline.Question, answer pipeline.Answer) {
	model := answer.ShadowFor(question)
	if model == nil || server.isStopping.Load() {
		return
	}
	giveBack, isTaken := server.spare.Take(1)
	if !isTaken {
		return
	}
	server.shadows.running.Go(func() {
		defer giveBack()
		defer func() {
			if crash := recover(); crash != nil { // it must not take the live requests with it
				slog.Error("a copy of a request has crashed", "request_id", question.ID, "error", crash)
			}
		}()
		if trace, wasAsked := server.pipeline.AskShadow(server.shadows.ctx, question, model); wasAsked {
			server.traces.Add(trace)
		}
	})
}

// StopShadows ends the copies that are still running. What they have used is paid for.
func (server *Server) StopShadows() {
	server.shadows.stop()
	server.shadows.running.Wait()
}
