#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "RidgeInteractionComponent.generated.h"

class AActor;

/**
 * Client aim selection plus authoritative server validation for world
 * interactions. The server re-checks target, range, visibility and permission.
 */
UCLASS(ClassGroup = (RIDGE), meta = (BlueprintSpawnableComponent))
class RIDGE_API URidgeInteractionComponent : public UActorComponent
{
    GENERATED_BODY()

public:
    URidgeInteractionComponent();

    UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "RIDGE|Interaction", meta = (ClampMin = "100.0", ClampMax = "1000.0"))
    float InteractionRange = 350.0f;

    UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "RIDGE|Interaction", meta = (ClampMin = "0.1", ClampMax = "1.0"))
    float ServerRequestCooldownSeconds = 0.25f;

    UFUNCTION(BlueprintCallable, Category = "RIDGE|Interaction")
    bool TryInteract();

protected:
    UFUNCTION(Server, Reliable)
    void ServerInteract(AActor* TargetActor);

private:
    float LastServerInteractionTime = -1000000.0f;
};
