#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RidgeWorldMeshActor.generated.h"

class UProceduralMeshComponent;
class UMaterialInterface;

UCLASS()
class RIDGE_API ARidgeWorldMeshActor : public AActor
{
    GENERATED_BODY()

public:
    ARidgeWorldMeshActor();

    UFUNCTION(BlueprintCallable, CallInEditor, Category="RIDGE|World")
    bool BuildWorldMesh(
        const TArray<FVector>& Vertices,
        const TArray<int32>& Triangles,
        bool bCreateCollision,
        bool bAffectNavigation
    );

    UFUNCTION(BlueprintCallable, CallInEditor, Category="RIDGE|World")
    void SetWorldMaterial(UMaterialInterface* Material);

    UFUNCTION(BlueprintCallable, CallInEditor, Category="RIDGE|World")
    void ClearWorldMesh();

    UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category="RIDGE|World")
    TObjectPtr<UProceduralMeshComponent> ProceduralMesh;

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category="RIDGE|World")
    TObjectPtr<UMaterialInterface> SurfaceMaterial;
};
